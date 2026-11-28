# Problem Tanımı (v0.1)

> **Not:** Bu, ilk taslak (v0.1). Faz 1'de güncellenecek: destek kuralı (%80), rehandling ve
> CoG'nin sayısal tanımı, yumuşak kargo stratejileri ve `can_rotate` ifadesinin düzeltilmesi.

## Amaç
Önceden belirlenmiş bir teslimat rotası için, kargoları (1) uygun araca atamak ve
(2) araç içinde teslimat sırasına, kargo özelliklerine ve güvenlik kurallarına
uygun şekilde 3 boyutlu olarak yerleştirmek.

## Girdiler
- Kargo listesi: ölçü, ağırlık, kırılganlık, üstüne konabilecek yük, dönebilirlik,
  tür (kutu / yumuşak), inecek durak numarası.
- Araç filosu: iç ölçüler, maksimum yük, sefer maliyeti.
- Rota: **girdi kabul edilir**; sadece durak sırası (1, 2, 3...) kullanılır.

## Çıktı
Her kargo için: atandığı araç, (x, y, z) konumu, yönelimi. Ayrıca KPI özeti.

## Koordinat sistemi
x = araç uzunluğu (0 = kabin, uzunluk = arka kapı), y = genişlik, z = yükseklik.
Kutuların kenarları eksenlere paraleldir.

## Sert kısıtlar (ihlal edilirse çözüm geçersiz)
1. Kargo araç sınırları içinde kalır.
2. Kargolar birbirinin içine girmez.
3. Kargo havada asılı kalmaz (zemine ya da başka kargonun üstüne oturur).
4. Araç toplam yük kapasitesi aşılmaz.
5. Bir kargonun üzerindeki toplam ağırlık, onun `max_load_on_top` değerini aşmaz.
6. Yumuşak (soft) kargonun üstüne hiçbir şey konmaz.
7. `can_rotate = False` olan kargo döndürülmez (sadece yüksekliği z'de kalır).

## Yumuşak kısıtlar (amaç fonksiyonunda cezalandırılır)
- **LIFO / rehandling:** Önce inecek kargo, sonra inecekten daha kapıya yakın olmalı.
  Bir kargoyu indirmek için önce başka bir kargo oynatılıyorsa bu 1 rehandling sayılır.
- Ağırlık merkezi araç merkezinden uzaklaştıkça ceza.

## Amaç fonksiyonu (ilk sürüm)
Araç maliyeti + a * (rehandling sayısı) + b * (ağırlık merkezi sapması)
(a, b katsayıları deneylerle ayarlanacak.)

## Kapsam dışı (şimdilik)
Rota üretimi, zaman pencereleri, aks yükü hesabı, uyumsuz kargo türleri,
düzensiz şekilli kargolar. Poşet/torba: ilk sürümde ezilebilir kutu olarak modellenir.

## Varsayımlar
- Tüm kargolar dikdörtgen prizma, ölçüleri kesin bilinir.
- Araç boş ve tek bölmelidir; kapı arkadadır.
- Teslimat sırası değişmez.
