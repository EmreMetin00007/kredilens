# KrediLens · BIST 500 veri hazırlığı

Ham veri, eğitim defterleri ve üretilen raporlar yerel çalışma paketindedir. Bu belgede ilgili dosya yolları referans olarak verilmiştir.

İlerleme paneli (`reports_xu500/index.html`) · İşlem durumu (`data/xu500/progress.json`) · Paket özeti (`dataset_xu500/manifest.json`) · İlk modelin test sonuçları (`finetune/pilot_01.html`)

## Kapsam

[KAP endeks sayfasındaki](https://www.kap.org.tr/tr/Endeksler) 17 Aralık 2026 tarihli XU500 listesi ile yerel PDF (`data/xu050/endeksler.pdf`) aynı sırada 500 şirket veriyor. Pay kodları ve şirket kimlikleri tekil. Şirket listesi tek tarihli bir kesit. Geçmiş endeks üyelikleri yeniden kurulmadı. Bu durum seçilim yanlılığı yaratabilir.

Bankalar, sigorta, GYO, finansal kiralama ve faktoring, aracı kurumlar, menkul kıymet ve girişim sermayesi yatırım ortaklıkları ve diğer ihtisas finans kuruluşları dışarıda tutuldu. Kalan 414 şirket karma faaliyetli holdingleri de içerir. KAP sınıflaması bir grup değerlendirmesinin yerini tutmaz. KCHOL ve SAHOL için önceki pilotun eşik kısıtları korundu.

[KAP bildirim sorgusundan](https://www.kap.org.tr/tr/bildirim-sorgu) 2025 başından kesim tarihine kadar 26 sorgu alındı. Mali yıl ve çeyrek etiketleri 2024 son çeyreği ile 2026 üçüncü çeyreği arasını kapsar. Yayın tarihi ile bilanço tarihi ayrı doğrulanır. Her dönemin güncel ve düzeltilen bildirim kimlikleri sabit katalogda (`data/xu500/catalog.lock.json`) saklanır. Faaliyet raporu bağlantıları için bildirim kimlikleri de tutulur. Bu tarama finansal bildirim HTML dosyalarını ve Türkçe mali tablo PDF eklerini indirir. Faaliyet raporlarının tam metinleri ve özel durum açıklamaları bu paketin dışındadır.

| Aşama | Dönem |
| --- | ---: |
| 500 şirket ve sekiz dönem | 4.000 |
| Sektör nedeniyle dışarıda | 688 |
| Sorguda karşılığı olmayan dönem | 187 |
| Aynı mali etikette birden fazla geçerli bildirim | 3 |
| Önceki çalışmayla birebir eşleşen | 328 |
| Yeni belge adayı | 2.794 |

Bu sayılar toplam 3.122 aday bildirim verir. Eksik dönemler sıfır kabul edilmez. ARENA ve BALSU'nun çakışan üç dönemi ayrı inceleme gerektirir. Baskı birimi, eşleşen kalemler, mali dönem ve eksik dipnotlar belge düzeyinde kontrol edilir. Tam eşleşme bulunmadığında alıntılar ve hesaplar otomatik eğitime alınmaz. Yeni şirketlerde doğrulanmış sütun eşlemesi yoksa döviz pozisyonu boş kalabilir. Banka faizleri yerine nakit akış düzeltmesi kullanılan oranlar yaklaşık olarak işaretlenir.

## Veri bölümleri

| Bölüm | Şirket | Katalogdaki aday dönem |
| --- | ---: | ---: |
| Eğitim | 347 | 2.610 |
| Yeni doğrulama | 31 | 236 |
| Yeni test | 28 | 212 |
| Eski değerlendirme | 8 | 64 |

Bölümler öğretmen çıktıları görülmeden sabitlendi. Önceki pilotun sekiz değerlendirme şirketi yeni eğitime giremez. Yeni doğrulama ve test hiç pilot şirketi içermez. Bazı şirketler ihtiyatlı olarak aynı gruba alındı. Gruplama tam bir ortaklık haritası sunmaz. Şirketler arası genellemeyi ölçer, ileri tarihli temerrüt performansını ölçmez.

## Paket dosyaları

- Eğitim taslakları (`dataset_xu500/train_draft.jsonl`) iki alanlı Türkçe model yanıtlarını içerir. Ham şirket adı ve öğretmen yanıtı modele verilen soruya eklenmez. Kaynak satırları şirket adlarını içerebilir.
- Etiket dayanakları (`dataset_xu500/labels.jsonl`) her öğretmen notunu konu, belge ve alıntıyla eşleştirir. Etiket inceleme sayfası (`reports_xu500/etiketler.html`) şirket, dönem, konu ve etiket grubuna göre filtrelenebilir.
- Yorum sırası (`dataset_xu500/teacher_queue.jsonl`) yalnız eğitim bölümündeki henüz etiketsiz sistem ve kullanıcı mesajlarını taşır. Değerlendirme için saklanan kimlik listesi (`dataset_xu500/reserved.jsonl`) cevap içermez. Ek denetim (`dataset_xu500/quarantine.jsonl`) etiket veya dayanak sorunları içindir.
- Hesaplar ve kaynak satırları `reports_xu500/<KAP kimliği>.json` dosyasında birlikte saklanır. Yeni bildirimlerin dosya özetleri `data/xu500/cache` altında tutulur. Çözülmüş uyarıların eski günlükleri korunduğu için güncel sayımda yalnız karşılığı olmayan dosyalar dikkate alınır.
- Yorum denetimi JSON alanlarını, yinelenen anahtarları, rakamları, desteklenmeyen konuları ve bazı çelişkili ifadeleri kontrol eder. Metnin tüm anlamını denetlemez. Etiket incelemesi tamamlanmadan yeni model başarısı çıkarılamaz.

## Çalışma ve devam

Kolektör Windows'ta tek işlem kilidi ile çalışır. Açık bilgisayar ve ağ bağlantısı gerekir. Çıktıları aynı kimlikteki eski pilot dosyalarına yazmaz. Başlatıldığında tamamlanan dosyaları kullanır. Panel sekiz işlenmiş kayıt arayla, paket ise on altı kayıt arayla ve tur sonunda güncellenir. Kayıt sayıları bu yüzden kısa süre farklı görünebilir.

İşlem durmuşsa ve klasörde `PAUSE` işareti yoksa aynı proje dizininde devam komutu aşağıdadır.

```powershell
Set-Location -LiteralPath 'C:\Users\emrem\kredilens'
.\.venv\Scripts\python.exe -u -m kredilens.xu500.worker
```

İndirmeyi duraklatmak için `data/xu500/PAUSE` adlı boş dosya oluşturulur. Devam etmek için işaretin adı değiştirilir. Donmuş kaynak listesi yeniden üretilmez. İşlem devam ederken ikinci bir indirme veya onarım başlatılmamalıdır. Tekil HTTP hataları ayrılır, erişim kısıtında ve ardışık hatalarda işlem durur.

Yerel denetim komutları model indirmez. Raporların tümünü PDF'den yeniden okuyan son komut uzun sürebilir ve sabit bir sonuç için indirme turu sonrasında çalıştırılır.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
.\.venv\Scripts\python.exe -m kredilens.xu500.process --check
```

## İndirme sonucu ve sınırlar

18 Aralık 2026 tarihinde 2.794 yeni belge çiftinin tamamı indirildi. İlk otomatik kontrolden 2.759 yeni dönem ve 328 pilot dönemi geçti. Birim veya bilanço eşleşmesi nedeniyle 34 dönem, kredi inceleme dipnotu bulunamadığı için bir dönem ayrıldı. Toplam 3.087 dönemin 2.584'ü eğitim, 231'i doğrulama, 208'i yeni test ve 64'ü eski değerlendirme bölümünde.

## Eğitim etiketleri

346 şirkete ait 2.584 eğitim döneminin tamamında taslak etiket var. Önceki 605 yorum korunuyor. Geçmiş dönemlere ait yeni yorumlar (`kredilens/xu500/teacher_history.tsv`) 309 şirketin 1.979 bildirimini kapsıyor. Bu satırların kaynak alanı `history`. Bunlar V2a tamamlandıktan sonra eklendi. V2a defteri 360 örneği koruyor. Ayrı V2b defteri 2.584 örneğin tümünü kullanıyor.

Codex her dönem için doğrulanabilen konu listesinden bir odak seçti. Denetçi görüşü ve döviz pozisyonu notları bildirim bazında yazıldı. Diğer konularda gözlem ve belge talebi cümleleri rasyolara, veri kapsamına ve dipnotlardaki ifadelere göre eşleştirildi. Tam yorumlar tekil olsa da ortak cümleler var. Bunlar otomatik denetimden geçen taslaklardır. Uzman onayı bulunmuyor.

Yeni etiketler için seçilen kaynak hücresinin veya PDF satırının alıntısı girdiyle birebir karşılaştırıldı. Faiz karşılama konusunda seçilen 261 yeni örneğin tamamında gider nakit akışındaki düzeltmeye dayanıyor. Döviz pozisyonu için seçilen yedi yeni örnek aynı şirkete ait. Etiket sayısı, her konu için şirket çeşitliliğini veya kredi tahsis başarısını ölçmez.

Önceki 605 yorum, yanıt eklenmeden önceki 1.979 girdi ve ayrılan 503 değerlendirme kaydı SHA-256 ile kontrol edilebilir. Bunun için `python -m unittest discover -s tests -p test_xu500_history.py` çalıştırılır.

## BIST 500 · V2b devam eğitimi

V2b eğitimi 323 adımda tamamlandı. V2b, ayrılan 28 şirketin 22’sinde taslak inceleme konusuyla eşleşti. V2a aynı sette 21 eşleşme elde etti. [V2b değerlendirme özeti](evaluation/v2b.md)

Colab defteri (`finetune/KrediLens_BIST500_V2b_Colab.ipynb`) · Son yerel gözlem (`finetune/xu500_v2b/status.json`) · Panel (`reports_xu500/index.html`)

18 Aralık 2026 tarihinde NVIDIA L4 üzerinde başlatıldı. Qwen2.5 14B Instruct ve V2a adaptörünün doğrulanmış kopyası Colab'da yüklenir. Sadece LoRA parametreleri güncellenir. Her kayıt bir kez kullanılır. 1.979 yeni örnek toplamın %76,6'sını oluşturur. Eğitim 323 güncelleme, etkin parti büyüklüğü 8 ve azami öğrenme hızı 0,00001 olarak ayarlandı. Bağlam sınırı 16.384 token, en uzun eğitim örneği 4.097 token.

Çalışma dizini `MyDrive/KrediLens/XU500/95f9649e2d1cd391` altındadır. İlk adımda, her 20 adımda ve 323. adımda modelin eğitilen parametreleri, AdamW ve rastgele sayı üreteçlerinin durumu yedeklenir. `progress.json` son devam kaydını gösterir. Oturum kesilirse aynı defter uyumlu paket sürümleriyle bu kaydı yükler. Etkin bir çalışma varken ikinci bir oturum başlatmayın. Yerel panel son gözlemin saatini gösterir.

Eğitimden sonra V2b adaptörü ayrı arşivlenir. `receipt.json` arşivin özetini, `complete.json` test dosyaları da doğrulandığında sonuçların özetlerini içerir. V2a ile aynı 31 doğrulama ve 28 test şirketi kullanılır. Python kuralı, V1, V2a ve V2b için konu eşleşmeleri karşılaştırılır. Bu testin taslak etiketleri ve sınırlı konu kapsamı uzman değerlendirmesinin yerini tutmaz.

Defterin kaynakları [finetune/v2b](finetune/v2b) altındadır. `python -m finetune.v2b.prepare` etiketleri kaynak kayıtlarla eşleştirir ve defteri yeniden üretir. Bu işlem model indirmez.

## BIST 500 · V2a devam eğitimi

V1 ve V2a karşılaştırması (`finetune/xu500_v2a/index.html`) · Eğitim günlüğü (`finetune/xu500_v2a/metrics.json`) · Test ölçümleri (`finetune/xu500_v2a/test.json`) · Arşiv kaydı (`finetune/xu500_v2a/status.json`)

Colab A100 üzerinde 45 güncelleme 465 saniyede tamamlandı. Doğrulama kaybı 1,6713'ten 1,3697'ye indi. Aynı 28 şirkette Python kuralı 17, V1 18 ve V2a 21 defa taslak konuyla eşleşti. BANVT, DGNMO ve SOKE için V2a'nın konu seçimi referansla eşleşti. V1'in eşleştiği 18 örneğin tümünde V2a da eşleşti. Küçük örneklem ve uzman görüşü eksikliği nedeniyle sonuç deneysel.

V2a yanıtlarının tamamı otomatik kontrolleri geçti. İçerik incelemesinde konu ile açıklamanın ayrıştığı ve aynı cümlenin iki şirket için kullanıldığı görüldü. BANVT ve DGNMO örneklerinde seçilen konu iyileşse de yorumun gerekçesi hâlâ zayıf. Bu örnekler raporda işaretlendi. Test cevapları eğitim etiketlerine eklenmedi.

Yeni Colab defteri (`finetune/KrediLens_BIST500_V2a_Colab.ipynb`) ilk pilotun özel Drive arşivinin SHA-256 değerini, Qwen sürümünü ve adaptör ayarlarını doğrular. Yeni oturumda temel model yalnızca Colab'a indirilir. V1 adaptörünün kopyası eğitime açık yüklenir. Yeni veri için AdamW yeniden başlatılır. İlk pilotun arşivine yazılmaz.

| Bölüm | Şirket | Örnek | Seçim |
| --- | ---: | ---: | --- |
| Eğitim | 328 | 360 | 341 yeni, 6 düzeltilmiş ve konu çeşitliliği için 13 pilot örneği |
| Doğrulama | 31 | 31 | Her şirketin son kullanılabilir döneminde konu ve yorum |
| Test | 28 | 28 | Her şirketin son kullanılabilir döneminde yalnızca beklenen konu |

Eğitim etiketleri taslaktır. Doğrulama ve test referansları (`finetune/xu500_holdout.tsv`) eğitimden önce ayrıldı. Test referansı modelin mesajlarına eklenmez. Testte doğru kabul edilen tek konu, aynı belgeye dayanan başka bir uygun yorumun değerini ölçmez. Tüm yeni test şirketlerinde doğrulanmış döviz pozisyonu eksik. İlk karşılaştırma kur riski performansını ölçmüyor. Faiz gideri 28 test örneğinin 16'sında nakit akış düzeltmesinden yaklaşık hesaplandı. Kalan 12'sinde veri bulunmuyor.

Bir turda 45 güncelleme yapılır. Öğrenme hızı en çok 0,00003, etkin parti büyüklüğü 8, bağlam sınırı 16.384 token. V1 ile aynı LoRA boyutları kullanılır. Her beş adımda ve son adımda devam kaydı alınır. Tahminler iki sürümde de aynı girdilerle, örnekleme kapalı olarak ve 96 yeni token sınırıyla üretilir. Python kuralı aynı 28 kayıtta ayrıca ölçülür. Önceki 32 dönemlik pilot testinin sayıları bu tabloyla doğrudan karşılaştırılamaz.

### Devam ve kontrol

1. Son gözlemi (`finetune/xu500_v2a/status.json`) kontrol edin. Açık bir eğitim varsa aynı işi yeniden başlatmayın.
2. Yeni oturum gerekirse V2a defterini BF16 destekli bir Colab GPU ile açın. Drive bağlantısını onaylayın. İlk üç kod hücresi yükleme, veri kontrolü ve başlatma içindir. Son hücre günlüğü gösterir. Aynı defter ve uyumlu paketler kullanıldığında son tam kayıttan devam edilir.
3. Bu deneyin özel klasörü `MyDrive/KrediLens/XU500/d36f0b624bf3d3d6` altındadır. Adaptör testten önce kaydedilir. Tamamlandığında ölçümler ve iki modelin test yanıtları aynı klasöre yazılır.
4. Yerel inceleme dosyaları `finetune/xu500_v2a` altındadır. Tamamlanmış ve doğrulanmış kayıtlar için `python -m finetune.xu500_review` sonuçları kaynaklarla eşleştirir. `python -m kredilens.xu500.dashboard` paneli yeniler. Bu komutlar model yüklemez.
