"""Measure real VNC -> real LVGL software flush on localhost (not panel FPS).

Usage: python tests/web_view_latency_fixture.py COMPILED_HOST_FIXTURE
No secrets, HA or device nodes. Does not send any input events.
"""
import json
import re
import socket
import statistics
import struct
import subprocess
import sys
import threading
import time


def measure(binary):
    sent, errors = {}, []
    stop = threading.Event()

    def exact(conn, n):
        result = bytearray()
        while len(result) < n:
            part = conn.recv(n-len(result))
            if not part:
                raise EOFError
            result.extend(part)
        return bytes(result)

    def serve(server):
        try:
            conn, _ = server.accept()
            with conn:
                conn.settimeout(20)
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                conn.sendall(b'RFB 003.008\n')
                assert exact(conn, 12) == b'RFB 003.008\n'
                conn.sendall(b'\x01\x01')
                assert exact(conn, 1) == b'\x01'
                conn.sendall(b'\0'*4)
                exact(conn, 1)
                fmt = struct.pack('>BBBBHHHBBB3x',16,16,0,1,31,63,31,11,5,0)
                conn.sendall(struct.pack('>HH',320,424)+fmt+struct.pack('>I',4)+b'TEST')
                seq = 0
                while not stop.is_set():
                    kind = exact(conn, 1)[0]
                    if kind == 0:
                        exact(conn, 19)
                    elif kind == 2:
                        header = exact(conn, 3)
                        exact(conn, struct.unpack('>H',header[1:])[0]*4)
                    elif kind == 3:
                        exact(conn, 9)
                        if seq == 60:
                            # A static server holds the next incremental request.
                            stop.wait(17)
                            return
                        seq += 1
                        small = 1 < seq <= 30
                        w,h,x,y = (10,10,310,414) if small else (320,424,0,0)
                        pixel = struct.pack('<H',0x1000+seq)
                        packet = b'\0\0\0\1'+struct.pack('>HHHHi',x,y,w,h,0)+pixel*(w*h)
                        start = time.monotonic_ns()
                        # The second half imitates a frame arriving in eight
                        # chunks over a non-instantaneous network. Deterministic.
                        if seq > 30:
                            chunk = (len(packet)+7)//8
                            for off in range(0,len(packet),chunk):
                                conn.sendall(packet[off:off+chunk])
                                time.sleep(.003)
                        else:
                            conn.sendall(packet)
                        sent[seq] = start
                    else:
                        raise AssertionError(f'Unexpected client message {kind}')
        except (EOFError, ConnectionResetError, BrokenPipeError):
            pass
        except Exception as exc:
            errors.append(repr(exc))

    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        server.bind(('127.0.0.1',25901))
        server.listen(1)
        server.settimeout(20)
        thread = threading.Thread(target=serve,args=(server,),daemon=True)
        thread.start()
        try:
            result = subprocess.run([str(binary)],capture_output=True,text=True,timeout=22)
        finally:
            stop.set()
            thread.join(2)
    assert not errors, errors
    assert result.returncode == 0, result.stderr[-3000:]
    shown = [(int(n),int(t),int(f)) for n,t,f in re.findall(r'PERF_FRAME (\d+) (\d+) (\d+)',result.stdout)]
    assert [n for n,_,_ in shown] == list(range(1,61)), (shown,result.stdout[-1000:])
    groups = {}
    for label,low,high in [('small_updates',2,30),('fragmented_full_frames',31,60)]:
        delays = [(t-sent[n])/1e6 for n,t,_ in shown if low <= n <= high]
        groups[label] = {'frames':len(delays),'median_ms':round(statistics.median(delays),2),
                         'p95_ms':round(sorted(delays)[int(.95*(len(delays)-1))],2)}
    groups['flush_calls'] = int(re.search(r'PERF_DONE (\d+)',result.stdout)[1])
    groups['scope'] = 'PC loopback, send to LVGL software flush; not panel latency'
    return groups


if __name__ == '__main__':
    print(json.dumps(measure(sys.argv[1]),indent=2))
