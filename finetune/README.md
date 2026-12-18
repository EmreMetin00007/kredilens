# KrediLens · Colab eğitim pilotu

Ham veri, eğitim defterleri ve üretilen raporlar yerel çalışma paketindedir. Bu belgede ilgili dosya yolları referans olarak verilmiştir.

Test karşılaştırması (`pilot_01.html`) · Eğitim günlüğü (`pilot_01/metrics.json`) · Yeniden eğitim için Colab defteri (`KrediLens_BIST50_Colab_v2.ipynb`) · [Veri kapsamı](../BIST50_8Q.md)

## İlk koşu

İlk defterle (`KrediLens_BIST50_Colab_v1.ipynb`) başlatılan Qwen2.5 14B Instruct eğitimi, Colab A100 40 GB üzerinde tek turda 33 güncellemeyi tamamladı. İlk 24 adımdan sonra bağlantı başka bir çalışma zamanına geçti. Önceki oturuma tekrar bağlanınca aynı sürecin tamamlandığı görüldü. Eğitim döngüsü 336,1 saniye sürdü. En yüksek ayrılmış GPU belleği 12,7 GiB oldu. Eğitimde kullanılmayan 32 doğrulama örneğinde yanıt başına ortalama token kaybı temel modelde 2,8676 ve adaptörle 1,5310 ölçüldü. Son adaptör testten önce sabitlendi.

Modelin yazdığı metin yalnızca iki alan içerir. Python geçerli konu seçiminin dayanak alıntısını kaynak kayda bağlar ve metni kredi inceleme taslağına ekler. Taslaklar (`pilot_01/drafts.jsonl`) ve test ölçümleri (`pilot_01/test.json`) model ağırlığı içermez.

### Testte ne ölçüldü?

32 ayrı bildirim, eğitimde ve doğrulamada yer almayan dört şirketi temsil ediyor. Bir şirket içindeki sekiz dönem birbirine bağlıdır. Her iki modele aynı 96 yeni token sınırı uygulandı. Temel modelde 25 JSON yanıtı tamamlanmadı. Ham yanıtta ilk alan olarak okunabilen konu harfini karşılaştırmak, konu seçimi ile biçim sorunlarını ayırmaya yardımcı oluyor.

| Ölçüm | Temel Qwen | QLoRA |
| --- | ---: | ---: |
| Okunabilen konunun öğretmenle eşleşmesi | 8/32 | 21/32 |
| Tam JSON ve eşleşen konu | 1/32 | 21/32 |
| Şemaya uyan yanıt | 7/32 | 32/32 |
| Ek biçim kontrolünü geçen | 7/32 | 26/32 |

Python kuralı 20/32 dönemle aynı konuyu seçti. Adaptörün bir örneklik üstünlüğü genelleme iddiası için zayıf kalıyor. Özellikle MAVI için yalnızca iki dönemde eşleşme oldu. AKSEN, PETKM ve PGSUS için sırasıyla yedi, altı ve altı dönem eşleşti.

Altı yorum beklenen nokta yerine soru işaretiyle bitti. Testten sonra eklenen iki kontrol, pozitif olmayan FAVÖK için kullanılan olumlu nitelemeleri ve doğrulanmamış nakit veya finansman açığı ifadelerini ayrıca işaretledi. Böylece yedi yorum daha ayrıldı. İnceleme listesinde (`pilot_01/screening.json`) gerekçeler yer alır. Kalan 19 taslağın tamamı uzman incelemesi gerektiriyor. Bu kontroller sınırlı bir ifade listesine dayanır ve özgün test puanlarını değiştirmez.

## Çalıştırma

1. Mevcut Colab defterini kullanın veya v2 dosyasını [Colab](https://colab.research.google.com/) üzerinden açın. A100 gibi BF16 destekli, en az 20 GiB boş GPU belleği olan bir Google çalışma zamanı seçin. V1 ilk deneyin arşividir.
2. İlk oturum hâlâ çalışıyorsa önce o oturumun durumunu kontrol edin. Devam eden işi yeniden başlatmayın. Yeni oturumda istenirse model indirme hücresindeki `DRIVE_KAYDI` kutusunu işaretleyin. Bu özellik varsayılan olarak kapalıdır. Google'ın izin ekranını yalnızca yedek istiyorsanız onaylayın.
3. Yeni çalışma zamanında sırayla tüm hücreleri çalıştırın. Modeli yalnızca barındırılan Colab makinesi indirir. Veri hücresi 328 kaydın özetlerini ve şirket ayrımını kontrol eder. Eğitim ve test ayrı alt süreçlerdir. Test eğitimi, arşivleme de testi bekler.
4. V2, her altı güncellemede ve son adımda adaptör, AdamW durumu ve rastgele sayı üreteci durumlarını kaydeder. Drive seçildiyse konum `MyDrive/KrediLens/pilot_02` olur. Aynı kod, veri, paket sürümleri ve model revizyonuyla uyumlu kayıt bulunursa oradan devam edilir. Aksi halde yeni bir eğitim başlar. V1 ara adaptörleri tam eğitim durumu içermez.
5. Başarılı koşunun çıktısı `/content/kredilens_xu050/KrediLens_XU050_QLoRA_*.zip` arşividir. Drive seçildiyse arşiv ayrıca `MyDrive/KrediLens` altına kopyalanır ve SHA-256 özeti karşılaştırılır. Arşivde temel model bulunmaz. Drive kapalıyken dosyalar yalnızca geçici oturumdadır.

## Yöntem ve kontrol

33 şirketten 264 eğitim, 4 şirketten 32 doğrulama ve 4 şirketten 32 test örneği kullanılır. 16.384 token üst sınırıdır. İlk eğitimde en uzun örnek 3.587 token tuttu. Tek tur 4 bit NF4 QLoRA, BF16 hesaplama, r=32, alpha=64 ve 8 örnekte bir güncelleme kullanılır. Hesaplar, skor alanı ve dayanak alıntıları Python tarafından korunur. Model yalnızca konu seçer ve inceleme cümlesi yazar.

Ölçüm, öğretmen taslağıyla konu eşleşmesi, biçim ve uygun kanıt seçimini kapsar. Şirketler arası bölünme, gelecekteki kredi performansını ölçmez. Sıfır uzman onayı vardır. Sonuçlar kredi kararı, derecelendirme veya temerrüt tahmini olarak kullanılmamalıdır.

Yerel kontrol için proje kökünden `python -m finetune.prepare` girdileri yeniler. `python -m unittest discover -s tests -p test_colab_pilot.py` model indirmeden defteri ve veri bölümünü denetler. Başarılı koşudan sonra yalnızca `metrics.json`, `test.json`, `base.jsonl` ve `tuned.jsonl` dosyaları `finetune/pilot_01/` altında bulunursa `python -m finetune.review` ile kanıta bağlı inceleme taslakları ve yerel karşılaştırma sayfası üretilebilir.
