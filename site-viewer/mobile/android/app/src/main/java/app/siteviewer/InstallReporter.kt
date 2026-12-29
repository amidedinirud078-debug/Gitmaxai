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
 */
class InstallReporter(private val context: Context) {

    private val prefs = context.getSharedPreferences("install", Context.MODE_PRIVATE)
    private val mainHandler = Handler(Looper.getMainLooper())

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

    fun reportOnce(onDone: (total: Int?, newVersion: String?, updateUrl: String?) -> Unit) {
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
            val update = get("/api/updates")
            val remoteVersion = update?.optString("version", "")?.takeIf { it.isNotBlank() }
            val url = update?.optString("url", "")?.takeIf { it.isNotBlank() }
            val hasNewVersion = remoteVersion != null && remoteVersion != BuildConfig.VERSION_NAME
            val firstRun = prefs.getBoolean(KEY_FIRST_RUN, true)
            prefs.edit().putBoolean(KEY_FIRST_RUN, false).apply()

            mainHandler.post {
                if (firstRun && (total != null || hasNewVersion)) {
                    onDone(total, if (hasNewVersion) remoteVersion else null, if (hasNewVersion) url else null)
                } else if (hasNewVersion) {
                    onDone(null, remoteVersion, url)
                }
            }
        }.start()
    }

    private companion object {
        const val KEY_ID = "install_id"
        const val KEY_FIRST_RUN = "first_run_done"
    }
}
