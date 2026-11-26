"""One-click local runner. Open browser only after the server responds."""
import socket
import threading
import time
import webbrowser
import uvicorn

PORT=8765
HOST='127.0.0.1'

def open_when_ready():
    for _ in range(60):
        try:
            with socket.create_connection((HOST,PORT),timeout=.6):
                webbrowser.open(f'http://{HOST}:{PORT}')
                return
        except OSError:
            time.sleep(.25)

if __name__=='__main__':
    threading.Thread(target=open_when_ready,daemon=True).start()
    uvicorn.run('app.main:app',host=HOST,port=PORT,log_level='info')
