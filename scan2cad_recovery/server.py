"""Loopback-only offline server with OS-selected port and startup handshake."""
from __future__ import annotations
import argparse,json,os,secrets,socket
from pathlib import Path
import uvicorn
from .api import create_app


def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument('--data-dir',type=Path,default=Path.home()/'.scan2cad-recovery')
    ap.add_argument('--port',type=int,default=0,help='0 selects an available loopback port')
    args=ap.parse_args(argv)
    if not 0<=args.port<=65535:ap.error('Invalid port')
    token=os.environ.get('SCAN2CAD_SESSION_TOKEN') or secrets.token_urlsafe(42)
    app=create_app(args.data_dir,token)
    # Keep the socket open from binding through Uvicorn startup; avoids a
    # TOCTOU race with other processes claiming the selected ephemeral port.
    sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        sock.bind(('127.0.0.1',args.port));sock.listen(128)
        port=sock.getsockname()[1]
        print(json.dumps({'status':'LISTEN_SOCKET_BOUND','listening_host':'127.0.0.1','port':port}),flush=True)
        print('Local preview token (do not share): '+token,flush=True)
        print(f'Open http://127.0.0.1:{port}/studio/',flush=True)
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,access_log=False))
        server.run(sockets=[sock])
    finally:sock.close()

if __name__=='__main__':main()
