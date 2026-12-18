"""Чтение "чёрного ящика" OS-808 из дампа flash (сектор 0x7F000).

Записи по 16 байт: magic u32 "O808", type u8, a/b/c u8, t u32 (тики по 150 мс), v u32.
  type 1 = boot      a = power_reset_src
  type 2 = audio     a = состояние (0 idle,1 music,2 call,3 tone,4 linein), b = громкость
  type 3 = pinscan   v = маска: b0 PA2(power), b1 DM(vol+), b2 DP, b3 PC4,
                                b4 PA3, b5 PA4, b6 PB4, b7 PB6, b8 PB7
  type 4 = heartbeat a = состояние, b = громкость, v = тик
  type 5 = probe     a = id, v = значение:
                        0 DAC_CON
                        1 DAC_LEN | DAC_PNS<<16
                        2 DAC_ADR
                        3 DAC_VL0
                        4 DAC_TM0
                        5 dac_hdl: state | mute<<8 | vol_l<<16 | vol_r<<24
                        6 dac_hdl: inited | channel<<8 | pd_ok<<16

Использование:
    python tools\\read-blackbox.py <дамп.bin>
"""
import struct
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

ADDR = 0x7F000
SIZE = 0x1000
MAGIC = 0x4F383038
STATE = {0: 'idle', 1: 'music', 2: 'call', 3: 'tone', 4: 'linein'}
EQMODE = ['normal', 'rock', 'pop', 'classic', 'jazz', 'country', 'CUSTOM']
CALLEV = {1: 'INCOME', 2: 'OUT', 3: 'ACTIVE', 4: 'HANGUP', 5: 'HFP RECONNECT'}


def s8(x):
    return x - 256 if x > 127 else x
PIN_NAMES = ['PA2(power)', 'DM(vol+)', 'DP', 'PC4', 'PA3', 'PA4', 'PB4', 'PB6', 'PB7',
              'PB0(?vol-)', 'PB1(?power)', 'PB2(?vol+)', 'PB3', 'PC0', 'PC1', 'PC2', 'PC3']  # OS808 v26
PROBE_NAMES = ['DAC_CON', 'DAC_LEN|PNS', 'DAC_ADR', 'DAC_VL0', 'DAC_TM0', 'dac_hdl1', 'dac_hdl2',
               'SYS_DIV', 'CLK_CON1', 'CLK_CON2', 'AD_PB4',
               'PB5', 'DACVDD', 'VOUTL', 'VOUTR', 'AD_PB4raw', 'gain|trim', 'DAC_peak']  # OS808 v33


def pins(mask):
    return ' '.join(PIN_NAMES[i] for i in range(len(PIN_NAMES)) if mask & (1 << i)) or '-'


def decode(d):
    for p in range(ADDR, ADDR + SIZE, 16):
        magic, typ, a, b, c, t, v = struct.unpack_from('<IBBBBII', d, p)
        if magic != MAGIC:
            continue
        ts = t * 0.15
        if typ == 1:
            print('[%8.2fs] BOOT  reset_src=0x%02X rec_size=%d' % (ts, a, b))
        elif typ == 2:
            if c:
                print('[%8.2fs] AUDIO state=%s vol=%d wtone=%d'
                      % (ts, STATE.get(a, a), b, c))
            else:
                print('[%8.2fs] AUDIO state=%s vol=%d' % (ts, STATE.get(a, a), b))
        elif typ == 3:
            print('[%8.2fs] PINS  mask=%03X  [%s]' % (ts, v, pins(v)))
            prev_pins = v
        elif typ == 4:
            print('[%8.2fs] HB    state=%s vol=%d tick=%d' % (ts, STATE.get(a, a), b, v))
        elif typ == 7:
            print('[%8.2fs] HB2   state=%s sfc_div=%d tick=%d' % (ts, STATE.get(a, a), b, v))
        elif typ == 6:
            print('[%8.2fs] KEY   DP(prev/vol-)=%d DM(next/vol+)=%d pb4=%d'
                  % (ts, a, b, v))
        elif typ == 8:
            PORT = {0: 'PORTA', 1: 'PORTB', 2: 'PORTC', 3: 'PORTD'}
            off = ''.join(' P%s%d' % (PORT.get(a, '?')[-1], i)
                          for i in range(16) if not (v >> i) & 1)
            print('[%8.2fs] PORT  %s IN=%04X низ:%s' % (ts, PORT.get(a, a), v, off or ' -'))
        elif typ == 9:
            print('[%8.2fs] ADC   %s=%d' % (ts, 'DP' if a == 0 else 'DM', v))
        elif typ == 11:
            REG = {0: 'DIR', 1: 'DIE', 2: 'PU', 3: 'PD', 4: 'IN'}
            off = ''.join(' PD%d' % i for i in range(8) if not (v >> i) & 1)
            print('[%8.2fs] PORTD %-3s = %04X низ:%s'
                  % (ts, REG.get(a, '?'), v, off or ' -'))
        elif typ == 10:
            print('[%8.2fs] KEYS  raw=%s dp=%d dm=%d pb4=%d'
                  % (ts, 'нет' if a == 0xFF else str(a), b, c, v))
        elif typ == 12:
            print('[%8.2fs] AMP   %s (state=%s tick=%d)'
                  % (ts, 'ON' if b else 'OFF', STATE.get(a, a), v))
        elif typ == 13:
            # OS808 v48: EQ (a = sub)
            if a == 1:
                rd = v & 0xFF
                m = b & 0x7F
                print('[%8.2fs] EQ    WRITE mode=0x%02X (%s) ret_mode=%d ret_data=%s'
                      % (ts, b, EQMODE[m] if m < len(EQMODE) else '?',
                         s8(c), 'skip' if rd == 0xFF else str(rd)))
            elif a == 2:
                print('[%8.2fs] EQ    INIT  have_data=%d have_mode=%d mode=0x%02X g=%d,%d,%d'
                      % (ts, b, c, (v >> 24) & 0xFF, s8((v >> 16) & 0xFF),
                         s8((v >> 8) & 0xFF), s8(v & 0xFF)))
            elif a == 3:
                print('[%8.2fs] EQ    APPLY mode=%d (%s) g=%d,%d,%d,%d,%d'
                      % (ts, b, EQMODE[b] if b < len(EQMODE) else '?', s8(c),
                         s8((v >> 24) & 0xFF), s8((v >> 16) & 0xFF),
                         s8((v >> 8) & 0xFF), s8(v & 0xFF)))
            else:
                print('[%8.2fs] EQ    ? a=%d b=%d c=%d v=%d' % (ts, a, b, c, v))
        elif typ == 14:
            print('[%8.2fs] CALL  %-13s call_status=%d'
                  % (ts, CALLEV.get(a, '? a=%d' % a), v & 0xFF))
        elif typ == 5:
            name = PROBE_NAMES[a] if a < len(PROBE_NAMES) else '?'
            if a == 5:
                print('[%8.2fs] PROBE %-12s state=%d mute=%d vol_l=%d vol_r=%d'
                      % (ts, name, v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF))
            elif a == 6:
                print('[%8.2fs] PROBE %-12s analog_inited=%d channel=%d pd_ok=%d'
                      % (ts, name, v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF))
            elif a == 1:
                print('[%8.2fs] PROBE %-12s len=%d pns=%d' % (ts, name, v & 0xFFFF, (v >> 16) & 0xFFFF))
            elif a == 11:
                print('[%8.2fs] PROBE %-12s OUT=%d DIR=%d DIE=%d PU=%d PD=%d read=%d'
                      % (ts, name, v & 1, (v >> 1) & 1, (v >> 2) & 1,
                         (v >> 3) & 1, (v >> 4) & 1, (v >> 5) & 1))
            elif a == 15:
                print('[%8.2fs] PROBE %-12s sample=%d get=%d' % (ts, name, v & 0xFFFF, (v >> 16) & 0xFFFF))
            elif a == 16:
                print('[%8.2fs] PROBE %-12s gain_l=%d gain_r=%d trim_l=%d trim_r=%d'
                      % (ts, name, v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF))
            elif a == 17:
                print('[%8.2fs] PROBE %-12s pk=%d%s' % (ts, name, v,
                      ' (ADDR bad!)' if v == 0xFFFFFFFF else ''))
            else:
                print('[%8.2fs] PROBE %-12s 0x%08X (%d)' % (ts, name, v, v))


def main():
    if len(sys.argv) < 2:
        raise SystemExit('usage: read-blackbox.py <dump.bin>')
    path = Path(sys.argv[1])
    d = path.read_bytes()
    print('дамп: %s (%d байт)' % (path, len(d)))
    if all(b == 0xFF for b in d[ADDR:ADDR + SIZE]):
        print('сектор 0x7F000 пуст (FF) — лога нет')
        return
    decode(d)


if __name__ == '__main__':
    main()
