# নিরাপদ সাইট ভিউয়ার — ফোন ভার্সন (APK) + টেলিগ্রাম বট

এই ফোল্ডারে তিনটি অংশ আছে:

| অংশ | ফাইল | কাজ |
|---|---|---|
| Android অ্যাপ | `android/` | ছোট WebView অ্যাপ; ভেতরে একই সাইট ভিউয়ার |
| সার্ভার | `backend/app.py` | ইনস্টল আইডি জমা রাখে, টেলিগ্রাম বট ও চ্যানেলে খবর পাঠায় |
| বিল্ড | `../../.github/workflows/site-viewer-apk.yml` | GitHub-এ APK তৈরি করে |

## ইনস্টল আইডি কী

অ্যাপ প্রথমবার খুললে একটি **র‍্যান্ডম আইডি** বানায় (যেমন `3F9A2B7C`)। ওই আইডি, ফোনের মডেল, অ্যান্ড্রয়েড ভার্সন ও অ্যাপ ভার্সন সার্ভারে যায়। ফোন নম্বর, নাম, ছবি, কন্টাক্ট বা অবস্থান যায় না। প্লে-স্টোরের নিয়ম মেনে অ্যাপ প্রথমবার খোলার সময় এটি ব্যবহারকারীকে জানায়।

## ১. লোকাল টেস্ট

```bash
cd site-viewer/mobile/backend
pip install -r requirements.txt
uvicorn app:app --reload --port 8000

# অন্য টার্মিনালে
curl -s localhost:8000/ | jq
curl -s -X POST localhost:8000/api/register \
  -H 'content-type: application/json' \
  -d '{"install_id":"test-1234-5678","app_version":"1.0.0","device_model":"Pixel 6","android_version":"Android 14"}'
curl -s localhost:8000/api/updates | jq
```

টোকেন সেট না থাকলে বট মেসেজ পাঠাবে না, শুধু লগে দেখাবে।

## ২. বট, চ্যানেল ও সার্ভার

`PROMPT-FOR-CHATGPT.md` ফাইলে পুরো ধাপ লেখা আছে। ওই লেখাটি ChatGPT-কে দিন।

## ৩. APK বিল্ড

1. GitHub রিপো বানান।
2. Settings → Secrets and variables → Actions → Variables-এ `BACKEND_URL` দিন (যেমন `https://site-viewer-api.onrender.com`)।
3. Actions → **Build Site Viewer APK** → Run workflow।
4. শেষ হলে artifact `site-viewer-apk` ডাউনলোড করুন।

### রিলিজ সাইন (Secrets)

আসল APK সাইন করতে Settings → Secrets and variables → Actions → **Secrets**-এ চারটি মান দিন। মান কোথাও লিখবেন না।

| Secret | কী |
|---|---|
| `KEYSTORE_BASE64` | keystore ফাইলের base64 |
| `KEYSTORE_PASSWORD` | keystore পাসওয়ার্ড |
| `KEY_ALIAS` | key-এর নাম |
| `KEY_PASSWORD` | key পাসওয়ার্ড |

keystore বানানো ও base64 করা:

```bash
keytool -genkeypair -v -keystore release.jks -alias siteviewer \
  -keyalg RSA -keysize 2048 -validity 10000
base64 -w0 release.jks   # এই লেখাটাই KEYSTORE_BASE64
```

`KEYSTORE_BASE64` থাকলে workflow `assembleRelease` চালায় ও `apksigner verify` দিয়ে সাইন দেখায়। না থাকলে debug APK বানায় আর একটি warning দেয়। keystore ফাইল কখনো repo-তে কমিট করবেন না (`*.jks` বাদ)।

নিজের কম্পিউটারে বিল্ড করতে (Java 17 আর Android SDK 34 লাগবে):

```bash
cd site-viewer/mobile/android
# আগে ওয়েব ফাইলগুলো assets-এ কপি করুন
gradle assembleDebug -PBACKEND_URL=https://আপনার-সার্ভার
# APK: app/build/outputs/apk/debug/app-debug.apk
```

ট্যাগ দিলে রিলিজেও APK যুক্ত হয়:

```bash
git tag apk-v1.0.0 && git push origin apk-v1.0.0
```

## ৪. নতুন আপডেট পাঠানোর নিয়ম

বটে লিখুন:

```
/setversion 1.1.0 https://github.com/USER/REPO/releases/download/apk-v1.1.0/app-debug.apk
/announce নতুন ভার্সনে ঠিকানা বার আরও বড় হয়েছে।
```

এরপর অ্যাপ খুললে `GET /api/updates` থেকে নতুন ভার্সন দেখাবে, এবং বট ও চ্যানেলে ঘোষণা যাবে।

## ৫. ডিভাইস যাচাই

অ্যাপ নিজেই ডিভাইস যাচাই করে। **ইউজারনেম, পাসওয়ার্ড বা OTP লাগে না।**

1. অ্যাপ প্রথমবার খুললে একটি র‍্যান্ডম ইনস্টল আইডি বানায় আর `/api/register`-এ পাঠায়।
2. সার্ভার ওই আইডি চিনলে `verified: true` আর একটি ছোট **ডিভাইস কোড** (৮ অক্ষর) ফেরত দেয়।
3. অ্যাপ উপরে সবসময় লেখা দেখায়: `✓ ডিভাইস যাচাই হয়েছে — কোড XXXXXXXX`।
4. ইন্টারনেট না থাকলে `/api/device/verify` আরেকবার চেষ্টা করে; না হলে শেষ জানা কোডটাই দেখায়।

কেউ হাতে আইডি বানিয়ে পাঠালে সেটি শুধু একটি নতুন সারি; কোনো লগইন বা ব্যক্তিগত তথ্য নেই।

## ৬. ভুয়া ইনস্টল আটকানো

- `/api/register` একই আইপি থেকে ঘণ্টায় সীমিত সংখ্যক বার চলে (`REGISTER_LIMIT_PER_HOUR`, ডিফল্ট ১০)। বেশি হলে `429` ফেরে, কিছুই সেভ হয় না।
- ঘণ্টায় নতুন ইনস্টলের খবর একটি সীমায় থাকে (`NEW_INSTALLS_PER_HOUR`, ডিফল্ট ৩০)। সীমা ছাড়ালে ইনস্টল সেভ হয়, কিন্তু বট/চ্যানেলে মেসেজ যায় না।
- একই ইনস্টল আইডি আবার এলে সার্ভার শুধু `last_seen` বাড়ায়। **চ্যানেলে নতুন মেসেজ যায় না** (`new: false, notified: false`)।

## ৭. নিরাপত্তা

- `WEBHOOK_SECRET` ছাড়া `/api/installs` ও `/api/announce` কাজ করে না।
- শুধু `ADMIN_CHAT_ID`-র মেসেজে বট সাড়া দেয়।
- APK-তে ক্যামেরা বা মাইকের অনুমতি নেই; WebView সব অনুরোধ `deny()` করে।
- Render-এর ফ্রি প্ল্যানে সার্ভার রিস্টার্ট হলে SQLite ফাইল মুছে যেতে পারে। পুরো ইতিহাস টেলিগ্রাম চ্যানেলে থেকে যায়। স্থায়ী ডেটা চাইলে Render Postgres যোগ করুন।
