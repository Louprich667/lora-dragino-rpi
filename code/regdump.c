// Outil de diagnostic : reutilise main.c tel quel, puis relit les registres du SX1276
#define main main_original
#include "main.c"
#undef main

static void dump(const char *etape) {
    byte op = readReg(REG_OPMODE);
    printf("%-28s OpMode=0x%02X (%s)  MC1=0x%02X  MC2=0x%02X  MC3=0x%02X  Sync=0x%02X  FRF=%02X%02X%02X\n",
           etape, op, (op & 0x80) ? "LoRa" : "FSK ",
           readReg(REG_MODEM_CONFIG), readReg(REG_MODEM_CONFIG2), readReg(REG_MODEM_CONFIG3),
           readReg(REG_SYNC_WORD), readReg(REG_FRF_MSB), readReg(REG_FRF_MID), readReg(REG_FRF_LSB));
}

int main(int argc, char *argv[]) {
    if (argc > 1) sf = (sf_t)atoi(argv[1]);
    wiringPiSetup();
    pinMode(ssPin, OUTPUT); pinMode(dio0, INPUT); pinMode(RST, OUTPUT);
    wiringPiSPISetup(CHANNEL, 500000);
    printf("SF demande dans le code : SF%d\n", sf);
    SetupLoRa();
    dump("apres SetupLoRa()");
    opmodeLora();
    opmode(OPMODE_STANDBY);
    dump("apres opmodeLora()+STANDBY");
    opmode(OPMODE_SLEEP);
    return 0;
}
