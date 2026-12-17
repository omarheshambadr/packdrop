# Max Compress → Release / R2

GitHub Action بسيط: **تديله لينك (أو أكتر) → يحمّل → يضغط بأقصى إعداد → يرفع → يديلك لينك تحميل**.

## الفكرة

- مدخلات ذكية: ملف واحد، مجلد listings، ريبو GitHub، أو قائمة URLs (بـ `@`).
- صيغ الضغط: `xz` (الافتراضي، `-9e` Extreme)، `7z` (LZMA2 Ultra)، `zstd` (`-22 --ultra`)، `zip`, `gz`, `bz2`.
- مكان الرفع:
  - **GitHub Releases** — لينك عام دائم، **حد 2GiB للملف الواحد**. أي أرشيف أكبر يتقسم تلقائياً.
  - **Cloudflare R2** — حد **~5 TiB للملف**، ** بدون أي تقسيم**، بدون رسوم تحميل (egress). محتاج Secrets.
  - `both` — الأرشيف الأصلي يترفع على R2 من غير تقسيم، والنسخة المقسّمة تترفع على Releases.

## هل التقسيم بيضر الملف؟

**لا.** `split` بيقسّم البايتات بس؛ `cat part.* > file` بيرجّع **نفس البايتات بالضبط** ونفس الـ SHA256. مفيش فقد بيانات ولا تغيير في المحتوى. بس لازم التجميع يحصل **قبل** فك الضغط — و`restore.sh` بيعمل ده أوتوماتيك. ومع R2 أصلاً مفيش تقسيم.

## الاستخدام

### 1) من واجهة GitHub
`Actions` → `Max Compress → Release / R2` → **Run workflow** → املأ `sources` واختار الصيغة والمكان.

### 2) من الـ CLI (أسرع)
```bash
gh workflow run compress.yml \
  -f sources='https://example.com/bigfile.img' \
  -f format=xz \
  -f upload_target=releases

# شوف النتيجة والروابط
gh run watch
```
أو لمجلد listing / أكتر من لينك:
```bash
gh workflow run compress.yml \
  -f sources=$'https://example.com/folder/\nhttps://example.com/other/file.zip' \
  -f format=7z \
  -f crawl_depth=1
```
أو قائمة URLs جوه ملف:text
```bash
gh workflow run compress.yml -f sources='@https://example.com/urls.txt' -f format=zstd
```

## الإدخالات

| الإدخال | الافتراضي | الشرح |
|---|---|---|
| `sources` | مطلوب | لينك في كل سطر. `#` للتعليق، `@URL` لقائمة URLs، رابط `github.com/o/r/tree/...` لريبو كامل |
| `format` | `xz` | `xz` / `7z` / `zstd` / `zip` / `gz` / `bz2` |
| `upload_target` | `releases` | `releases` / `r2` / `both` |
| `archive_name` | تلقائي | اسم الأرشيف الناتج |
| `release_tag` | تلقائي | تاج الريليز (لو موجود هيعمل upload وتحديث) |
| `split_mb` | `1900` | حد التقسيم لـ Releases (لازم < 2048) |
| `r2_prefix` | `compressed` | مسار الوجهة داخل الـ bucket |
| `crawl_depth` | `1` | عمق الزحف داخل مجلد الـ listing |
| `threads` | `1` | خيوط xz: `1` = أفضل ضغط، `0` = أسرع |
| `extract_archives` | `false` | فك الأرشيفات النزّلة قبل إعادة الضغط |

## إعداد Cloudflare R2 (اختياري)

1. اعمل Bucket في Cloudflare R2 → فعّل **Public access** (أو اربط domain خاص).
2. اعمل **R2 API Token** بصلاحية `Object Read & Write` على الـ bucket.
3. في الريبو: `Settings` → `Secrets and variables` → `Actions`، ضيف:

| Secret | القيمة |
|---|---|
| `R2_ACCOUNT_ID` | Account ID من R2 overview |
| `R2_ACCESS_KEY_ID` | Token Access Key |
| `R2_SECRET_ACCESS_KEY` | Token Secret Key |
| `R2_BUCKET` | اسم الـ bucket |
| `R2_PUBLIC_BASE_URL` | رابط الـ bucket العام، مثال: `https://files.example.com` أو رابط `r2.dev` |

بعدها اختار `upload_target: r2` (من غير تقسيم) أو `both`.

## الاستعادة

كل ريليز فيه `restore.sh` و`RESTORE.md` وملفات الـ checksum:

```bash
# نزّل كل الملفات في مجلد واحد ثم:
sudo apt install xz-utils zstd p7zip-full unzip   # لو مش متثبتة
bash restore.sh
```

السكربت بيعمل: تجميع الأجزاء → `sha256sum -c` → فك الضغط في مجلد `*_restored/`.

## حدود مهمة

- **Releases:** 2GiB للملف الواحد، 1000 ملف للريليز، بدون حد إجمالي.
- **R2:** حتى ~5 TiB للملف (multipart)، 10GB storage مجاني/شهر، تحميل مجاني.
- **الـ runner:** قرص ~14GB و RAM ~7GB، job حتى 6 ساعات.أي أرشيف أكبر من القرص مش هيشتغل — استخدم R2 مع ملفات أصغر أو قسّم المصدر بنفسك.
- البيانات اللي أصلاً مضغوطة (zip/mp4/png/apk) مش هتصغر كتير. الأرشيفات اللي فيها مساحات فاضية/أصفار هي اللي بتستفيد أقصى ضغط.
- الريليز عام: أي حد عنده اللينك يقدر يحمّل. لو البيانات حساسة اعمل الريبو private أو استخدم R2 مع domain محمي.

## ملفات المشروع

```
.github/workflows/compress.yml   # الـ workflow
scripts/fetch_sources.py          # تحميل ذكي للمدخلات
scripts/extract_archives.py       # فك اختياري قبل إعادة الضغط
scripts/compress.sh               # أوامر الضغط بأقصى إعداد
scripts/restore.sh                # تجميع + تحقق + فك ضغط
```
