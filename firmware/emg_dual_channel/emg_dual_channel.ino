/*
 * EMG Dual Channel — UDP Sender
 * Bioingeniería II — Proyecto EMG Dino
 *
 * DOS canales independientes:
 *   Canal 1 (ADC_PIN_JUMP)  — músculo SALTAR    → GPIO34
 *   Canal 2 (ADC_PIN_DUCK)  — músculo AGACHARSE → GPIO35
 *
 * Protocolo UDP (2 bytes por paquete):
 *   Byte 0 — CANAL:  0x01 = saltar  |  0x02 = agacharse
 *   Byte 1 — ESTADO: 0x01 = activo  |  0x00 = reposo
 *
 * Solo se envía cuando el estado CAMBIA (flanco).
 *
 * Umbrales independientes por canal, con histéresis:
 *   JUMP  (GPIO34): ON=295 mV  OFF=275 mV
 *   DUCK  (GPIO35): ON=200 mV  OFF= 80 mV
 */

#include <WiFi.h>
#include <WiFiUdp.h>
#include <math.h>
#include "secrets.h"

// ── Red ───────────────────────────────────────────────────────────────────────
// WIFI_SSID, WIFI_PASSWORD y TARGET_IP se definen en secrets.h (no versionado).
// Copia secrets.example.h como secrets.h y pon tus datos.
const char*    SSID       = WIFI_SSID;
const char*    PASSWORD   = WIFI_PASSWORD;
const uint16_t UDP_PORT   = 4242;

// ── Pines ADC (solo ADC1 — compatible con WiFi) ───────────────────────────────
#define ADC_PIN_JUMP  34   // GPIO34 — músculo saltar
#define ADC_PIN_DUCK  35   // GPIO35 — músculo agacharse

// ── Señal ─────────────────────────────────────────────────────────────────────
#define SAMPLE_RATE_HZ  1000
#define WINDOW_SIZE      50   // 50 muestras a 1 kHz = 50 ms por ventana RMS
// Offset para señal centrada en 2V: 2.0/3.3 × 4095 = 2481 cuentas
#define ADC_OFFSET      2481
#define ADC_REF_MV      3300.0f
#define ADC_RES         4095.0f

// ── Umbrales con histéresis — independientes por canal ────────────────────────
// Canal JUMP  (GPIO34): ON=295 mV  OFF=275 mV  (histéresis 20 mV)
// Canal DUCK  (GPIO35): ON=200 mV  OFF= 80 mV  (histéresis 120 mV)
const float THRESHOLD_ON_JUMP  = 295.0f;
const float THRESHOLD_OFF_JUMP = 275.0f;
const float THRESHOLD_ON_DUCK  = 200.0f;
const float THRESHOLD_OFF_DUCK =  80.0f;

// ── Protocolo ─────────────────────────────────────────────────────────────────
#define CANAL_SALTAR   0x01
#define CANAL_AGACHAR  0x02
#define ESTADO_ACTIVO  0x01
#define ESTADO_REPOSO  0x00

// ── ISR — canal JUMP ──────────────────────────────────────────────────────────
volatile uint32_t accumJ = 0, captAccumJ = 0;
volatile uint16_t cntJ   = 0, captCntJ   = 0;
volatile bool     readyJ = false;

// ── ISR — canal DUCK ──────────────────────────────────────────────────────────
volatile uint32_t accumD = 0, captAccumD = 0;
volatile uint16_t cntD   = 0, captCntD   = 0;
volatile bool     readyD = false;

hw_timer_t*  samplingTimer = nullptr;
portMUX_TYPE timerMux      = portMUX_INITIALIZER_UNLOCKED;
WiFiUDP      udp;

// Estado actual de cada canal (para histéresis y detección de flancos)
bool stateJump = false;
bool stateDuck = false;

// Contador para print periódico de calibración
uint32_t winCount = 0;
#define PRINT_EVERY  5   // cada 5 ventanas = 500 ms

// ─────────────────────────────────────────────────────────────────────────────
void IRAM_ATTR onSamplingTimer() {
    portENTER_CRITICAL_ISR(&timerMux);

    // Canal JUMP
    int32_t rJ  = (int32_t)analogRead(ADC_PIN_JUMP) - ADC_OFFSET;
    accumJ     += (uint32_t)(rJ * rJ);
    cntJ++;
    if (cntJ >= WINDOW_SIZE) {
        captAccumJ = accumJ; captCntJ = cntJ;
        accumJ = 0; cntJ = 0; readyJ = true;
    }

    // Canal DUCK
    int32_t rD  = (int32_t)analogRead(ADC_PIN_DUCK) - ADC_OFFSET;
    accumD     += (uint32_t)(rD * rD);
    cntD++;
    if (cntD >= WINDOW_SIZE) {
        captAccumD = accumD; captCntD = cntD;
        accumD = 0; cntD = 0; readyD = true;
    }

    portEXIT_CRITICAL_ISR(&timerMux);
}

// ─────────────────────────────────────────────────────────────────────────────
float calcRMS(uint32_t ac, uint16_t n) {
    return sqrtf((float)ac / (float)n) * (ADC_REF_MV / ADC_RES);
}

void sendEvent(uint8_t canal, bool activo) {
    uint8_t pkt[2] = { canal, activo ? ESTADO_ACTIVO : ESTADO_REPOSO };
    udp.beginPacket(TARGET_IP, UDP_PORT);
    udp.write(pkt, 2);
    udp.endPacket();
}

// Aplica histéresis con umbrales explícitos; devuelve true si hubo cambio
bool applyHysteresis(float rms, bool &state, float thOn, float thOff) {
    bool prev = state;
    if (!state && rms >= thOn)   state = true;   // activar
    if ( state && rms <  thOff)  state = false;  // desactivar
    return state != prev;
}

// ─────────────────────────────────────────────────────────────────────────────
void setup() {
    Serial.begin(115200);

    analogReadResolution(12);
    analogSetAttenuation(ADC_11db);
    pinMode(ADC_PIN_JUMP, INPUT);
    pinMode(ADC_PIN_DUCK, INPUT);

    Serial.printf("\nConectando a %s", SSID);
    WiFi.begin(SSID, PASSWORD);
    while (WiFi.status() != WL_CONNECTED) {
        delay(500); Serial.print(".");
    }
    Serial.printf("\nWiFi OK — IP: %s\n", WiFi.localIP().toString().c_str());
    Serial.printf("Enviando a %s:%d\n\n", TARGET_IP, UDP_PORT);

    udp.begin(UDP_PORT);

    // Timer Core 3.x
    samplingTimer = timerBegin(1000000);
    timerAttachInterrupt(samplingTimer, &onSamplingTimer);
    timerAlarm(samplingTimer, 1000, true, 0);

    Serial.printf("GPIO%d=SALTAR    ON=%.0f mV  OFF=%.0f mV\n",
                  ADC_PIN_JUMP, THRESHOLD_ON_JUMP,  THRESHOLD_OFF_JUMP);
    Serial.printf("GPIO%d=AGACHARSE ON=%.0f mV  OFF=%.0f mV\n\n",
                  ADC_PIN_DUCK, THRESHOLD_ON_DUCK,  THRESHOLD_OFF_DUCK);
    Serial.println("CH    RMS(mV)   estado");
    Serial.println("----  --------  --------");

    sendEvent(CANAL_SALTAR,  false);
    sendEvent(CANAL_AGACHAR, false);
}

// ─────────────────────────────────────────────────────────────────────────────
void loop() {
    winCount++;

    // ── Canal SALTAR ──────────────────────────────────────────────────────────
    if (readyJ) {
        uint32_t a; uint16_t n;
        portENTER_CRITICAL(&timerMux);
        a = captAccumJ; n = captCntJ; readyJ = false;
        portEXIT_CRITICAL(&timerMux);

        float rms     = calcRMS(a, n);
        bool  changed = applyHysteresis(rms, stateJump,
                                        THRESHOLD_ON_JUMP, THRESHOLD_OFF_JUMP);

        if (changed) {
            sendEvent(CANAL_SALTAR, stateJump);
            Serial.printf("JUMP  %8.1f  >> %s\n",
                          rms, stateJump ? "ACTIVO" : "reposo");
        } else if (winCount % PRINT_EVERY == 0) {
            Serial.printf("JUMP  %8.1f  [%s]\n",
                          rms, stateJump ? "activo" : "reposo");
        }
    }

    // ── Canal DUCK ────────────────────────────────────────────────────────────
    if (readyD) {
        uint32_t a; uint16_t n;
        portENTER_CRITICAL(&timerMux);
        a = captAccumD; n = captCntD; readyD = false;
        portEXIT_CRITICAL(&timerMux);

        float rms     = calcRMS(a, n);
        bool  changed = applyHysteresis(rms, stateDuck,
                                        THRESHOLD_ON_DUCK, THRESHOLD_OFF_DUCK);

        if (changed) {
            sendEvent(CANAL_AGACHAR, stateDuck);
            Serial.printf("DUCK  %8.1f  >> %s\n",
                          rms, stateDuck ? "ACTIVO" : "reposo");
        } else if (winCount % PRINT_EVERY == 0) {
            Serial.printf("DUCK  %8.1f  [%s]\n",
                          rms, stateDuck ? "activo" : "reposo");
        }
    }
}
