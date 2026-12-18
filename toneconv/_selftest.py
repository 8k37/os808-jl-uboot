import sys, os, math, struct
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.chdir(HERE)
from g729a import G729Aencoder, G729Adecoder

# 1 кГц синус, 0.5 с, 8 кГц, s16
pcm = b''.join(struct.pack('<h', int(12000*math.sin(2*math.pi*1000*i/8000))) for i in range(4000))
enc = G729Aencoder()
out = bytearray()
for i in range(0, len(pcm), 160):
    fr = pcm[i:i+160]
    if len(fr) < 160: fr = fr + b'\x00'*(160-len(fr))
    out += enc.process(bytearray(fr))
print('encoded:', len(out), 'bytes (frames=%d)' % (len(out)//10))
dec = G729Adecoder()
pcm2 = bytearray()
for i in range(0, len(out), 10):
    pcm2 += dec.process(bytearray(out[i:i+10]))
print('decoded:', len(pcm2), 'bytes')
s = struct.unpack('<%dh' % (len(pcm2)//2), bytes(pcm2))
print('peak:', max(abs(x) for x in s), 'rms:', int((sum(x*x for x in s)/len(s))**0.5))
