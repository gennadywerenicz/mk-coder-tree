/* Конфигурация из цифр ТЗ. Менять только через ТЗ дерева. */
#ifndef APP_CONFIG_H
#define APP_CONFIG_H

/* Ток вентилятора максимум?, А */
#define CFG_OUTPUT_CURRENT_A (3)
/* Частота PWM?, Гц */
#define CFG_PWM_FREQ_HZ (25000)
/* Рампа разгона?, с */
#define CFG_RAMP_S (2)
/* Температура минимум диапазона?, °C */
#define CFG_MEAS_MIN (-20)
/* Температура максимум диапазона?, °C */
#define CFG_MEAS_MAX (120)
/* Точность температуры нужна?, °C */
#define CFG_MEAS_ACCURACY (1)
/* Гистерезис/полоса регулирования?, °C */
#define CFG_HYSTERESIS (2)
/* Период опроса датчика?, мс */
#define CFG_SENSOR_PERIOD_MS (100)
/* Постоянная времени фильтра измерения?, мс */
#define CFG_FILTER_TAU_MS (200)
/* Температура среды минимум?, °C */
#define CFG_ENV_TEMP_MIN_C (-20)
/* Температура среды максимум?, °C */
#define CFG_ENV_TEMP_MAX_C (60)
/* Отключение аварии за?, мс */
#define CFG_FAULT_TIME_MS (100)
/* Питание минимум?, В */
#define CFG_SUPPLY_MIN_V (9)
/* Питание максимум?, В */
#define CFG_SUPPLY_MAX_V (16)
/* Ток логики максимум?, мА */
#define CFG_LOGIC_CURRENT_MA (100)
/* Период управления?, мс */
#define CFG_CONTROL_PERIOD_MS (100)
/* Скорость UART?, бод */
#define CFG_UART_BAUD (115200)
/* Потеря связи дольше — безопасное состояние?, мс */
#define CFG_LINK_TIMEOUT_MS (500)
/* Период кадров связи?, мс */
#define CFG_FRAME_PERIOD_MS (100)
/* Подтверждение включения удержанием?, мс */
#define CFG_CONFIRM_MS (1000)
/* Антидребезг кнопки?, мс */
#define CFG_DEBOUNCE_MS (20)
/* Объём настроек?, байт */
#define CFG_SETTINGS_BYTES (64)
/* Минимальный интервал записи в хранение?, с */
#define CFG_STORAGE_MIN_WRITE_INTERVAL_S (10)
/* Уставка минимум?, ед */
#define CFG_SETPOINT_MIN (15)
/* Уставка максимум?, ед */
#define CFG_SETPOINT_MAX (85)
/* Датчик недостоверен дольше — безопасное состояние?, мс */
#define CFG_SENSOR_FAIL_MS (1000)
/* Постоянная времени объекта?, с */
#define CFG_PLANT_TAU_S (5)
/* Запаздывание объекта?, с */
#define CFG_DEAD_TIME_S (1)
/* Время установления нужно?, с */
#define CFG_SETTLING_TIME_S (20)
/* Перерегулирование допустимо?, % */
#define CFG_OVERSHOOT_PERCENT (10)
/* Выход регулятора минимум?, % */
#define CFG_OUTPUT_MIN_PERCENT (0)
/* Выход регулятора максимум?, % */
#define CFG_OUTPUT_MAX_PERCENT (100)
/* Предел интегральной составляющей?, % */
#define CFG_INTEGRAL_LIMIT_PERCENT (100)
/* Аварию на стенде доказать отключением за?, мс */
#define CFG_ACCEPT_FAULT_MS (100)

#endif
