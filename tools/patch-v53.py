# -*- coding: utf-8 -*-
"""OS808 v53: убрать щелчок при включении (анти-поп вокруг усилителя).

ЧТО БЫЛО (v47..v52, os808_amp_update):
    звук появился -> ждём 120 мс -> PB5=0 (усилитель включился).
В момент PB5=0 усилитель открывается, когда в ЦАП уже идёт сигнал
(стартовый тон). Усилитель + его собственный переходный процесс дают
ступеньку на выходе -> слышно щелчок.

ЧТО СТАЛО (v53):
    звук появился -> сразу ГЛУШИМ ЦАП (audio_dac_vol_mute(1,1) через
    app_audio_mute) -> PB5=0 (усилитель просыпается в полной тишине)
    -> через 80 мс ПЛАВНО открываем ЦАП (audio_dac_vol_mute(0,1)).
    На выходе усилителя нет ступеньки: он видит тишину и до, и во время
    своего включения, а звук входит с fade.
    При уходе в тишину ЦАП глушится ДО закрытия усилителя (иначе щелчок
    на последнем сэмпле).

Используется штатный API `app_audio_mute(AUDIO_MUTE_DEFAULT/UNMUTE_DEFAULT)`
(`cpu/br25/audio_common/app_audio.c:737`, внутри `audio_dac_vol_mute(x, 1)`
- цифровое затухание). В SDK он больше нигде не вызывается (только в
закомментированном `#if 0`), поэтому конфликта нет.

Файл — UTF-8/LF, наш собственный. Запуск: python tools\\patch-v53.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

SRC = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
MARK = 'OS808 v53'

OLD = '''    if (st != APP_AUDIO_STATE_IDLE) {
        idle_cnt = 0;
        if (!amp_on) {
            /*OS808 v49: let the DAC power-up transient pass while
              the amp is still in shutdown (3 x 40 ms = 120 ms).
              Otherwise it is heard as a click right before the
              start-up tone.*/
            if (on_cnt < 3) {
                on_cnt++;
                return;
            }
            amp_on = 1;
            gpio_set_output_value(IO_PORTB_05, 0);
'''

NEW = '''    if (st != APP_AUDIO_STATE_IDLE) {
        idle_cnt = 0;
        if (!amp_on) {
            /*OS808 v53: анти-поп. ЦАП глушим ДО включения усилителя,
              чтобы усилитель просыпался в тишине, а звук открывался
              плавно уже после него. Раньше (v49) усилитель открывался
              на живом сигнале - это и был щелчок при включении.*/
            if (on_cnt == 0) {
                app_audio_mute(AUDIO_MUTE_DEFAULT);   /*audio_dac_vol_mute(1,1)*/
            }
            if (on_cnt < 2) {                         /* 2 x 40 мс = 80 мс */
                on_cnt++;
                return;
            }
            amp_on = 1;
            gpio_set_output_value(IO_PORTB_05, 0);
            app_audio_mute(AUDIO_UNMUTE_DEFAULT);     /*audio_dac_vol_mute(0,1)*/
'''

OLD2 = '''        if (idle_cnt < 255) {
            idle_cnt++;
        }
        if (amp_on && idle_cnt >= 30) {   /* 30 x 40 мс = 1.2 c тишины */
            amp_on = 0;
            gpio_set_output_value(IO_PORTB_05, 1);
            os808_log_put(12, st, 0, 0, os808_tick); /*amp off*/
        }
'''

NEW2 = '''        if (idle_cnt < 255) {
            idle_cnt++;
        }
        if (idle_cnt == 1 && amp_on) {
            /*OS808 v53: перед закрытием усилителя уводим ЦАП в тишину,
              иначе щелчок от последнего сэмпла/остатка в буфере*/
            app_audio_mute(AUDIO_MUTE_DEFAULT);
        }
        if (amp_on && idle_cnt >= 30) {   /* 30 x 40 мс = 1.2 c тишины */
            amp_on = 0;
            gpio_set_output_value(IO_PORTB_05, 1);
            os808_log_put(12, st, 0, 0, os808_tick); /*amp off*/
        }
'''


def main():
    d = SRC.read_text(encoding='utf-8')
    if MARK in d:
        print('board .c: уже пропатчен (v53)')
        return
    n1 = d.count(OLD)
    n2 = d.count(OLD2)
    if n1 != 1 or n2 != 1:
        raise SystemExit('шаблон не найден: OLD=%d OLD2=%d' % (n1, n2))
    d = d.replace(OLD, NEW, 1)
    d = d.replace(OLD2, NEW2, 1)
    SRC.write_text(d, encoding='utf-8')
    print('board .c: os808_amp_update -> анти-поп (mute ЦАП вокруг PB5)')
    print('OK')


main()