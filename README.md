# UYAP Evrak Asistanı

[![Sürüm](https://img.shields.io/github/v/release/akyworks/uyap-evrak-asistani?label=s%C3%BCr%C3%BCm)](https://github.com/akyworks/uyap-evrak-asistani/releases/latest)
[![Lisans](https://img.shields.io/badge/lisans-GPL--3.0-green.svg)](LICENSE)

Avukatlar, hukuk büroları ve adliye personeli için evrak programı. PDF, UDF, Word, TIFF ve fotoğrafları tek pencerede açar, düzenler, birleştirir ve dönüştürür. Bütün işlemler bilgisayarınızda yapılır; evrakınız internete gönderilmez.

![Filigran, Aslı Gibidir kaşesi, PDF şifreleme, karartma, birleştirme ve taranmış evrakta arama](tanitim.webp)

## İndirme

[**Son sürümü indirin**](https://github.com/akyworks/uyap-evrak-asistani/releases/latest)

| | Dosya | Gereken |
|---|---|---|
| **Windows** | `UYAP.Evrak.Asistani.exe` | Windows 10 ya da 11 (64 bit) |
| **Mac** | `UYAP.Evrak.Asistani-macOS.zip` | macOS 14.4 ve üstü, Apple işlemci (M1 ve sonrası) |

macOS 12, 13 ya da 14.4'ten eski bir macOS 14 kullanıyorsanız [2.2.0 sürümünde](https://github.com/akyworks/uyap-evrak-asistani/releases/tag/v2.2.0) kalın.

- **Windows:** Kurulum gerekmez, dosyaya çift tıklayın. Windows "bilgisayarınızı korudu" uyarısı gösterirse **Ek bilgi** ve **Yine de çalıştır** düğmelerine basın.
- **Mac:** Zip'i açın, çıkan uygulamayı **Uygulamalar** klasörüne taşıyın. Uygulama Apple'ın denetiminden geçmiştir.

2.x kullanıyorsanız yeni dosyayı eskisinin yerine koymanız yeterlidir; ayarlarınız korunur.

## Özellikler

![UYAP Evrak Asistanı](ekran.png)

**Evrakı okuma ve düzenleme**
- PDF, UDF, TIFF ve fotoğrafları aynı pencerede açma, büyüteç, belgede arama
- Paragrafın yazısını düzenleme; not, fosforlu kalem, yazı ekleme
- Sayfaları sıralama, döndürme, silme; boş ve aynı sayfaları bulma
- Taranmış sayfadaki Türkçe yazıyı tanıma ve kopyalama
- Soluk taramayı koyulaştırma, telefonla çekilmiş kâğıt fotoğrafını düzeltme

**Birleştirme ve bölme**
- PDF, UDF, Word ve görselleri tek PDF yapma
- Ek numarası, ek kapağı, tıklanabilir ek listesi, ayrı delil listesi
- Dosyayı küçültme ve UYAP'a yüklenebilecek boyutta parçalara bölme
- Evrakları, sıralarını ve notlarınızı tek **dava dosyasında** saklama

**Dönüştürme**
- UDF'den PDF'e ve Word'e, Word'den UDF'e ve PDF'e, PDF'ten UDF'e ve Word'e
- Eski Word dosyalarını (`.doc`) açma
- Evraktaki yazıyı, tarihleri ve tutarları listeleme

**Gizlilik ve imza**
- T.C. kimlik numarası, IBAN, telefon ve seçtiğiniz kelimeleri kalıcı karartma
- Dosyadaki yazar adı ve düzenleme izleri gibi gizli bilgileri temizleme
- e-İmzalı evrakta imzalayanı ve zamanı gösterme (imzanın geçerliliğini doğrulamaz)
- "Aslı Gibidir" kaşesi, filigran, PDF şifresi

Özgün dosyanız değişmez; her işlem yeni bir dosya oluşturur. Dönüştürülen evrakı göndermeden önce gözden geçirin. Ayrıntılar programdaki **Nasıl kullanılır?** sayfasında.

## 3.0'da değişenler

- Pencere baştan tasarlandı; evrak, araçları ve listesi aynı yerde.
- UYAP TIFF Görüntüleyici'nin özellikleri bu programın içine alındı.
- Yazı düzenleme, yazı tanıma, telefon fotoğrafı düzeltme, dava dosyası, tarih ve tutar listesi, PDF şifresi ve `.doc` desteği eklendi.
- Word'den PDF'e çevirmek için artık Microsoft Word gerekmez.
- **Yapay zekâ özeti kaldırıldı:** mahkeme kararlarında tarafları karıştırabiliyordu. Önceki sürümde indirdiğiniz modeli (yaklaşık 3 GB) **Ayarlar** sayfasından silebilirsiniz.
- Mac için en eski sürüm macOS 14.4 oldu.

## Gizlilik

Program evrakınızı hiçbir sunucuya göndermez. İnternete yalnızca yeni sürüm olup olmadığına bakmak için bağlanır; bunu Ayarlar'dan kapatabilirsiniz.

Ayarlar Windows'ta `%APPDATA%\UyapAsistani`, Mac'te `~/Library/Application Support/UyapAsistani` klasöründe durur.

## Kaynak koddan çalıştırma

Python 3.12 gerekir.

```bash
pip install -r requirements.txt
python -m evrak
```

Paketlemek için `pip install pyinstaller`, sonra Windows'ta `python -m PyInstaller evrak-windows.spec`, Mac'te `python -m PyInstaller evrak-macos.spec`.

## Emeği geçenler

Zafer Kaya, yanu34

## Lisans

[GNU General Public License v3.0](LICENSE). Kullanılan açık kaynak bileşenler: Qt ve PySide6 (LGPL 3.0), PyMuPDF (AGPL 3.0), Tesseract Türkçe verisi (Apache 2.0), dxpdf, python-docx, msdoc2docx ve truststore (MIT), Pillow (MIT-CMU), lxml (BSD). Lisans metinleri programla birlikte gelir.
