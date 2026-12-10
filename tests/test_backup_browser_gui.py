"""Chromium uploads a scan and downloads a workspace ZIP over Uvicorn HTTP."""
from __future__ import annotations
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
import httpx
import pytest
from scan2cad_recovery.workspace_backup import verify
from conftest import create_project_in_browser, reveal_studio_control, ROOT,PLY,find_chrome
pytestmark = pytest.mark.browser


def test_chromium_workspace_download_confirmation_and_restorable_zip(
    tmp_path: Path,
) -> None:
    pw=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if not chrome:pytest.skip('Chromium not installed')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='web-backup-'+('x'*38)
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    proc=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'workspace'),'--port',str(port)],cwd=ROOT,
        env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        address=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=address,trust_env=False,timeout=85) as client:
            for _ in range(80):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.15)
            else:raise AssertionError('Server not listening')
            with pw.sync_playwright() as play:
                browser=play.chromium.launch(executable_path=chrome,headless=True,
                    args=['--no-sandbox','--disable-dev-shm-usage'])
                context=browser.new_context(accept_downloads=True)
                page=context.new_page()
                page.goto(address+'/studio/')
                page.locator('#studio-language').select_option('cs')
                create_project_in_browser(page)
                page.locator('#wizard-file-input').set_input_files(str(PLY))
                page.locator('#wizard-step-2').wait_for(state='visible')
                page.locator('#project').filter(has_text='revize 1').wait_for(state='attached')
                project_id=page.locator('#project-list').input_value()
                page.locator('#studio-primary-nav a[href="#projects-overview"]').click()
                page.locator(f'.projects-overview-card[data-project-id="{project_id}"]').wait_for(state='visible')
                page.locator('#studio-primary-nav a[href="#editor-panel"]').click()
                reveal_studio_control(page, '#scan-view-load').click()
                reveal_studio_control(page, '#log')
                page.locator('#log').filter(has_text='Náhled skenu: 3000 bodů.').wait_for()
                reveal_studio_control(page, '#backup-export')
                page.locator('#backup-export').click()
                page.locator('#log').filter(has_text='Potvrďte, že berete na vědomí nešifrovanou podobu zálohy.').wait_for()
                page.locator('#backup-confirm').check()
                with page.expect_download(timeout=40_000) as result:
                    page.locator('#backup-export').click()
                download=result.value
                assert download.suggested_filename=='scan2cad-workspace.s2cbak'
                destination=tmp_path/'downloaded.s2cbak';download.save_as(destination)
                assert verify(destination)['projects']==1
                assert not page.locator('#backup-confirm').is_checked()
                if os.environ.get('SCAN2CAD_BACKUP_SCREENSHOT'):
                    page.screenshot(path=os.environ['SCAN2CAD_BACKUP_SCREENSHOT'],full_page=True)
                browser.close()
    finally:
        proc.terminate()
        try:proc.wait(timeout=7)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=7)
