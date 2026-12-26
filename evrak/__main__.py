"""Giriş noktası:  python -m evrak [dosya ...]"""
import sys


def main():
    if len(sys.argv) >= 3 and sys.argv[1] in ("--ai-cihazlar", "--ai-gpu-dogrula"):
        # Yapay zekâ ekran kartı denemeleri penceresiz alt süreçte çalışır
        from evrak.cekirdek import yapayzeka
        if sys.argv[1] == "--ai-cihazlar":
            yapayzeka._ai_cihazlari_yaz(sys.argv[2])
        else:
            yapayzeka._ai_gpu_dogrula_yaz(sys.argv[2], sys.argv[3])
        return 0
    from evrak.arayuz.uygulama import calistir
    return calistir(sys.argv)


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
