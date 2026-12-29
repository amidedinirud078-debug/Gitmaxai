package app.siteviewer

import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.Looper
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID

/**
 * Sends one random install ID to the backend, so the admin sees how many
 * devices installed the app. The ID is not a phone ID and can be reset by
 * clearing the app data.
 *
 * The server sends back a short device code. A known install ID counts as a
 * verified device: there is no user name, password or OTP.
 */
class InstallReporter(private val context: Context) {

    private val prefs = context.getSharedPreferences("install", Context.MODE_PRIVATE)
    private val mainHandler = Handler(Looper.getMainLooper())

    data class Report(
        val total: Int? = null,
        val newVersion: String? = null,
        val updateUrl: String? = null,
        val deviceCode: String? = null,
        val verified: Boolean = false,
    )

    private fun installId(): String {
        prefs.getString(KEY_ID, null)?.let { return it }
        val fresh = UUID.randomUUID().toString()
        prefs.edit().putString(KEY_ID, fresh).apply()
        return fresh
    }

    private fun post(path: String, body: String): JSONObject? {
        val base = BuildConfig.BACKEND_URL.trimEnd('/')
        if (base.isEmpty() || base.contains("example")) return null
        return try {
            val connection = URL("$base$path").openConnection() as HttpURLConnection
            connection.requestMethod = "POST"
            connection.connectTimeout = 10_000
            connection.readTimeout = 10_000
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
            connection.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            if (connection.responseCode !in 200..299) null
            else connection.inputStream.bufferedReader().use { JSONObject(it.readText()) }
        } catch (error: Exception) {
            null
        }
    }

    private fun get(path: String): JSONObject? {
        val base = BuildConfig.BACKEND_URL.trimEnd('/')
        if (base.isEmpty() || base.contains("example")) return null
        return try {
            val connection = URL("$base$path").openConnection() as HttpURLConnection
            connection.connectTimeout = 10_000
            connection.readTimeout = 10_000
            if (connection.responseCode !in 200..299) null
            else connection.inputStream.bufferedReader().use { JSONObject(it.readText()) }
        } catch (error: Exception) {
            null
        }
    }

    /** The last code the server gave us, so the banner still shows offline. */
    fun savedDeviceCode(): String? = prefs.getString(KEY_DEVICE_CODE, null)

    fun reportOnce(onDone: (Report) -> Unit) {
        Thread {
            val body = JSONObject()
                .put("install_id", installId())
                .put("app_version", BuildConfig.VERSION_NAME)
                .put("device_model", "${Build.MANUFACTURER} ${Build.MODEL}".trim())
                .put("android_version", "Android ${Build.VERSION.RELEASE}")
                .put("source", "apk")
                .toString()

            val registered = post("/api/register", body)
            val total = registered?.optInt("total", -1)?.takeIf { it >= 0 }

            var code = registered?.optString("device_code", "")?.takeIf { it.isNotBlank() }
            var verified = registered?.optBoolean("verified", false) == true
            if (code == null || !verified) {
                // Server did not answer (no internet or flood guard). Ask once more.
                val check = post(
                    "/api/device/verify",
                    JSONObject().put("install_id", installId()).toString(),
                )
                if (check != null) {
                    verified = check.optBoolean("verified", false)
                    code = check.optString("device_code", "").takeIf { it.isNotBlank() }
                }
            }
            if (verified && code != null) {
                prefs.edit()
                    .putString(KEY_DEVICE_CODE, code)
                    .putBoolean(KEY_VERIFIED, true)
                    .apply()
            } else {
                code = savedDeviceCode()
                verified = prefs.getBoolean(KEY_VERIFIED, false) && code != null
            }

            val update = get("/api/updates")
            val remoteVersion = update?.optString("version", "")?.takeIf { it.isNotBlank() }
            val url = update?.optString("url", "")?.takeIf { it.isNotBlank() }
            val hasNewVersion = remoteVersion != null && remoteVersion != BuildConfig.VERSION_NAME
            val firstRun = prefs.getBoolean(KEY_FIRST_RUN, true)
            prefs.edit().putBoolean(KEY_FIRST_RUN, false).apply()

            val report = Report(
                total = if (firstRun) total else null,
                newVersion = if (hasNewVersion) remoteVersion else null,
                updateUrl = if (hasNewVersion) url else null,
                deviceCode = code,
                verified = verified,
            )
            mainHandler.post { onDone(report) }
        }.start()
    }

    private companion object {
        const val KEY_ID = "install_id"
        const val KEY_FIRST_RUN = "first_run_done"
        const val KEY_DEVICE_CODE = "device_code"
        const val KEY_VERIFIED = "device_verified"
    }
}
