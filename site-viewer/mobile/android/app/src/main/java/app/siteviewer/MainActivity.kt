package app.siteviewer

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.os.Message
import android.util.TypedValue
import android.view.Gravity
import android.webkit.PermissionRequest
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.LinearLayout
import android.widget.TextView
import androidx.webkit.WebViewAssetLoader

/**
 * The whole app is the small web viewer from site-viewer/, loaded from the
 * APK itself. Camera and microphone are denied at the WebView level.
 */
class MainActivity : Activity() {

    private lateinit var webView: WebView
    private lateinit var statusView: TextView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val assetLoader = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()

        webView = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.allowFileAccess = false
            settings.mediaPlaybackRequiresUserGesture = true
            settings.setSupportMultipleWindows(true)

            webChromeClient = object : WebChromeClient() {
                // No site inside the app can ask for the camera or the microphone.
                override fun onPermissionRequest(request: PermissionRequest) {
                    request.deny()
                }

                // "নতুন ট্যাবে খুলুন" opens the phone browser instead.
                override fun onCreateWindow(
                    view: WebView,
                    isDialog: Boolean,
                    isUserGesture: Boolean,
                    resultMsg: Message,
                ): Boolean {
                    val popup = WebView(this@MainActivity)
                    popup.webViewClient = object : WebViewClient() {
                        override fun shouldOverrideUrlLoading(
                            temp: WebView,
                            request: WebResourceRequest,
                        ): Boolean {
                            startActivity(Intent(Intent.ACTION_VIEW, request.url))
                            temp.destroy()
                            return true
                        }
                    }
                    (resultMsg.obj as WebView.WebViewTransport).webView = popup
                    resultMsg.sendToTarget()
                    return true
                }
            }

            webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(
                    view: WebView,
                    request: WebResourceRequest,
                ): WebResourceResponse? = assetLoader.shouldInterceptRequest(request.url)

                override fun shouldOverrideUrlLoading(
                    view: WebView,
                    request: WebResourceRequest,
                ): Boolean {
                    val scheme = request.url.scheme ?: return true
                    // http and https links stay inside the viewer.
                    return !(scheme == "http" || scheme == "https")
                }
            }

            loadUrl("https://appassets.androidplatform.net/assets/www/index.html")
        }

        statusView = TextView(this).apply {
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
            setTextColor(Color.WHITE)
            setBackgroundColor(Color.parseColor("#1F2937"))
            gravity = Gravity.CENTER_VERTICAL
            setPadding(24, 12, 24, 12)
            text = "ডিভাইস যাচাই হচ্ছে…"
        }

        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(
                statusView,
                LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                ),
            )
            addView(
                webView,
                LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    0,
                    1f,
                ),
            )
        }

        setContentView(layout)

        val reporter = InstallReporter(this)
        reporter.savedDeviceCode()?.let { showVerifiedBanner(it) }

        reporter.reportOnce { report ->
            if (report.verified && report.deviceCode != null) {
                showVerifiedBanner(report.deviceCode)
            } else {
                statusView.text = "ডিভাইস যাচাই হয়নি — ইন্টারনেট দেখুন"
            }
            if (report.total != null || report.newVersion != null || report.deviceCode != null) {
                showFirstRunNotice(report)
            }
        }
    }

    private fun showVerifiedBanner(code: String) {
        // No user name, password or OTP: the install ID itself is the device.
        statusView.text = "✓ ডিভাইস যাচাই হয়েছে — কোড $code (ইউজারনেম/পাসওয়ার্ড/OTP লাগে না)"
    }

    private fun showFirstRunNotice(report: InstallReporter.Report) {
        val message = buildString {
            append("এই অ্যাপ ক্যামেরা বা মাইক ব্যবহার করে না।\n\n")
            append("ইনস্টল গোনার জন্য অ্যাপটি একবার একটি র‍্যান্ডম ইনস্টল আইডি পাঠায়। ")
            append("আপনার ফোনের নম্বর, নাম, ছবি বা অবস্থান পাঠানো হয় না।\n\n")
            if (report.verified && report.deviceCode != null) {
                append("ডিভাইস যাচাই হয়েছে — কোড ${report.deviceCode}। ")
                append("কোনো ইউজারনেম, পাসওয়ার্ড বা OTP লাগবে না।")
            } else {
                append("ডিভাইস এখনো যাচাই হয়নি — ইন্টারনেট থাকলে নিজেই যাচাই হবে।")
            }
            if (report.total != null) append("\n\nএখন পর্যন্ত মোট ইনস্টল: ${report.total}")
            if (report.newVersion != null) append("\n\nনতুন ভার্সন পাওয়া গেছে: ${report.newVersion}")
            if (report.updateUrl != null) append("\n${report.updateUrl}")
        }
        AlertDialog.Builder(this)
            .setTitle("পরিষ্কার তথ্য")
            .setMessage(message)
            .setPositiveButton("বুঝেছি", null)
            .show()
    }

    @Suppress("DEPRECATION")
    override fun onBackPressed() {
        if (this::webView.isInitialized && webView.canGoBack()) {
            webView.goBack()
        } else {
            super.onBackPressed()
        }
    }

    override fun onDestroy() {
        if (this::webView.isInitialized) {
            webView.destroy()
        }
        super.onDestroy()
    }
}
