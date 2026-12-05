package dev.resiltrace.probe

import android.content.ContentProvider
import android.content.ContentValues
import android.content.pm.ApplicationInfo
import android.database.Cursor
import android.net.Uri
import android.os.Bundle
import org.json.JSONArray
import org.json.JSONObject

/**
 * Snapshot returned by an instrumented debug build over ADB `content call`.
 * Field names match ResilTrace's Python AST assertion expressions (e.g. `outbox.pendingCount`).
 */
data class ProbeSnapshot(
    val pendingOutboxCount: Int,
    val failedOutboxCount: Int,
    val syncState: String,
    val totalNotesCount: Int,
    val records: List<Map<String, Any?>> = emptyList(),
) {
    fun toJsonString(): String {
        val recordsArray = JSONArray()
        for (row in records) {
            val obj = JSONObject()
            for ((k, v) in row) {
                obj.put(k, v ?: JSONObject.NULL)
            }
            recordsArray.put(obj)
        }

        val outbox = JSONObject()
            .put("pendingCount", pendingOutboxCount)
            .put("failedCount", failedOutboxCount)
            .put("syncState", syncState)

        val notes = JSONObject()
            .put("totalCount", totalNotesCount)
            .put("records", recordsArray)

        return JSONObject()
            .put("outbox", outbox)
            .put("notes", notes)
            .toString()
    }
}

/**
 * Application-provided debug hook implemented in `src/debug/` to expose Room/outbox state.
 */
interface StateProbeHandler {
    fun inspectState(clientId: String?): ProbeSnapshot
    fun configureDebugMode(mode: String) {}
}

/**
 * Registry holding the active [StateProbeHandler] for the debug process.
 */
object ResilTraceProbeRegistry {
    @Volatile
    var handler: StateProbeHandler? = null
}

/**
 * Debug-only ContentProvider queried by ResilTrace over `adb shell content call`.
 * Enforces `ApplicationInfo.FLAG_DEBUGGABLE` on every call and refuses release builds.
 */
open class ResilTraceProbeProvider : ContentProvider() {

    override fun onCreate(): Boolean = true

    override fun call(method: String, arg: String?, extras: Bundle?): Bundle {
        val ctx = context ?: throw IllegalStateException("ContentProvider context unavailable")
        val isDebuggable = (ctx.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE) != 0
        if (!isDebuggable) {
            throw SecurityException("ResilTraceProbe refuses execution in non-debuggable builds.")
        }

        val handler = ResilTraceProbeRegistry.handler
            ?: throw IllegalStateException("No StateProbeHandler registered in ResilTraceProbeRegistry.")

        val argJson = if (arg.isNullOrBlank()) JSONObject() else JSONObject(arg)

        val responseJson = when (method) {
            "inspect_state" -> {
                val clientId = argJson.optString("client_id", "").ifBlank { null }
                handler.inspectState(clientId).toJsonString()
            }
            "set_debug_mode" -> {
                val mode = argJson.optString("mode", "none")
                handler.configureDebugMode(mode)
                JSONObject().put("ok", true).put("mode", mode).toString()
            }
            else -> throw IllegalArgumentException("Unsupported ResilTraceProbe method: $method")
        }

        return Bundle().apply {
            putString("result", responseJson)
        }
    }

    override fun query(
        uri: Uri,
        projection: Array<out String>?,
        selection: String?,
        selectionArgs: Array<out String>?,
        sortOrder: String?,
    ): Cursor? = null

    override fun getType(uri: Uri): String? = null
    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun delete(uri: Uri, selection: String?, selectionArgs: Array<out String>?): Int = 0
    override fun update(
        uri: Uri,
        values: ContentValues?,
        selection: String?,
        selectionArgs: Array<out String>?,
    ): Int = 0
}
