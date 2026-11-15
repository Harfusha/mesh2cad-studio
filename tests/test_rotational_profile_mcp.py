"""Profile disagreement must reach an MCP client as a question."""
import json
import sys

import anyio
import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from scan2cad_recovery.importers import write_binary_ply
from test_scan_cleaning_mcp import _project_with_scans
import pytest
pytestmark = pytest.mark.unit


def test_mcp_asks_when_rotational_profiles_disagree(tmp_path):
    _, project, _, _, _ = _project_with_scans(tmp_path)
    points = []
    for sector in range(4):
        for angle in np.linspace(sector*np.pi/2+.1, (sector+1)*np.pi/2-.1, 12):
            for height in np.linspace(0, 3, 10):
                radius = 4. if sector == 3 else 1.
                points.append([radius*np.cos(angle), radius*np.sin(angle), height])
    scan_path = tmp_path / 'asymmetric.ply'
    write_binary_ply(scan_path, np.asarray(points))

    async def run():
        params = StdioServerParameters(command=sys.executable, args=[
            '-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path)])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                async def call(name, args):
                    response = await session.call_tool(name, args)
                    assert not response.isError
                    return json.loads(response.content[0].text)
                scan = await call('project_add_scan', {'project_id':project, 'input_path':str(scan_path),
                                                       'expected_revision':3})
                result = await call('symmetry_repair_propose', {
                    'project_id':project, 'asset_id':scan['asset_id'], 'expected_revision':scan['revision'],
                    'mode':'ROTATIONAL_AXIS', 'gizmo':'line', 'axis_origin':[0,0,0], 'axis_direction':[0,0,1]})
                assert result['status'] == 'NEEDS_CLARIFICATION'
                assert result['reason'] == 'ROTATIONAL_INTENT_UNCLEAR'
                assert result['question'] and not result['candidate_created']
                assert result['four_sector_similarity'] < .8
    anyio.run(run)


def asymmetry_points():
    points=[]
    for sector in range(4):
        for angle in np.linspace(sector*np.pi/2+.1,(sector+1)*np.pi/2-.1,12):
            for height in np.linspace(0,3,10):
                points.append([np.cos(angle),np.sin(angle),height])
    for angle in np.linspace(4.9,6.1,12):
        for height in np.linspace(1.1,1.9,35):
            points.append([4*np.cos(angle),4*np.sin(angle),height])
    return np.asarray(points)


def test_mcp_resume_after_protecting_intentional_asymmetry(tmp_path):
    _, project, _, _, _ = _project_with_scans(tmp_path)
    scan_path=tmp_path/'intentional-asymmetry.ply'
    write_binary_ply(scan_path,asymmetry_points())

    async def run():
        params=StdioServerParameters(command=sys.executable,args=[
            '-m','scan2cad_recovery.mcp_server','--data-dir',str(tmp_path)])
        async with stdio_client(params) as (reader,writer):
            async with ClientSession(reader,writer) as session:
                await session.initialize()
                async def call(name,args):
                    response=await session.call_tool(name,args)
                    assert not response.isError
                    return json.loads(response.content[0].text)
                scan=await call('project_add_scan',{'project_id':project,'input_path':str(scan_path),'expected_revision':3})
                proposal=await call('symmetry_repair_propose',{
                    'project_id':project,'asset_id':scan['asset_id'],'expected_revision':scan['revision'],
                    'mode':'ROTATIONAL_AXIS','gizmo':'line','axis_origin':[0,0,0],'axis_direction':[0,0,1]})
                assert proposal['status']=='NEEDS_CLARIFICATION' and proposal['question']
                resumed=await call('scan_cleaning_resume',{
                    'project_id':project,'workflow_id':proposal['workflow_id'],
                    'expected_revision':proposal['revision'],
                    'excluded_regions':[{'center':[2.83,-2.83,1.5],'radius':3.0}]})
                assert resumed['status']=='REVIEW_REQUIRED'
                assert resumed['workflow_id']==proposal['workflow_id']
                assert resumed['revision']>proposal['revision']
                assert not resumed['candidate_created']
                assert resumed['four_sector_similarity']>.99
    anyio.run(run)
