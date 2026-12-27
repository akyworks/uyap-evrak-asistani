"""Giriş noktası:  python -m evrak [dosya ...]"""
import sys


def main():
    if len(sys.argv) == 5 and sys.argv[1] == "--yazi-tani":
        from evrak.cekirdek import yazi_tanima
        return yazi_tanima.alt_surec(*sys.argv[2:])
    from evrak.arayuz.uygulama import calistir
    return calistir(sys.argv)


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
