package ru.keshakhl.app

import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.work.*
import kotlinx.coroutines.launch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.util.concurrent.TimeUnit

private val Navy = Color(0xFF071321)
private val Panel = Color(0xFF112338)
private val Blue = Color(0xFF35A8FF)
private val Muted = Color(0xFF9FB2C8)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        scheduleDailyRefresh(this)
        setContent { KeshaKHLApp(this) }
    }
}

fun scheduleDailyRefresh(context: Context) {
    val request = PeriodicWorkRequestBuilder<RefreshWorker>(24, TimeUnit.HOURS)
        .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
        .build()
    WorkManager.getInstance(context).enqueueUniquePeriodicWork(
        "keshakhl_daily_refresh", ExistingPeriodicWorkPolicy.KEEP, request
    )
}

class RefreshWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val prefs = applicationContext.getSharedPreferences("khl", Context.MODE_PRIVATE)
        val url = prefs.getString("server_url", "") ?: ""
        val token = prefs.getString("admin_token", "") ?: ""
        if (url.isBlank() || token.isBlank()) return Result.success()
        return try {
            Api.refresh(url, token)
            Result.success()
        } catch (_: Exception) { Result.retry() }
    }
}

data class Prediction(
    val match: String, val date: String, val market: String, val odds: String,
    val probability: String, val reason: String, val risk: String, val status: String
)

object Api {
    private val client = OkHttpClient()
    private suspend fun get(url: String): String = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(url.trimEnd('/')).get().build()
        client.newCall(req).execute().use { response ->
            if (!response.isSuccessful) error("Сервер ответил ${response.code}")
            response.body?.string() ?: "{}"
        }
    }
    private suspend fun post(url: String, token: String): String = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(url.trimEnd('/') + "/api/refresh").header("X-Admin-Token", token).post(
            okhttp3.RequestBody.create(null, ByteArray(0))
        ).build()
        client.newCall(req).execute().use { response ->
            if (!response.isSuccessful) error("Сервер ответил ${response.code}")
            response.body?.string() ?: "{}"
        }
    }
    suspend fun refresh(base: String, token: String) = post(base, token)
    suspend fun latest(base: String): Prediction? {
        val raw = get(base.trimEnd('/') + "/api/prediction/latest")
        val o = JSONObject(raw)
        if (o.optBoolean("empty", false)) return null
        return Prediction(
            o.optString("match", "Матч не указан"), o.optString("date", ""),
            o.optString("market", ""), o.optString("odds", ""),
            o.optString("probability", ""), o.optString("reason", ""),
            o.optString("risk", ""), o.optString("status", "Ожидает результата")
        )
    }
    suspend fun stats(base: String): JSONObject {
        return JSONObject(get(base.trimEnd('/') + "/api/stats"))
    }
    suspend fun today(base: String): List<String> {
        val raw = get(base.trimEnd('/') + "/api/today")
        val arr = JSONObject(raw).optJSONArray("matches") ?: return emptyList()
        return (0 until arr.length()).map { arr.optJSONObject(it)?.optString("name") ?: "" }.filter { it.isNotBlank() }
    }
}

@Composable
fun KeshaKHLApp(context: Context) {
    val prefs = remember { context.getSharedPreferences("khl", Context.MODE_PRIVATE) }
    var server by remember { mutableStateOf(prefs.getString("server_url", "") ?: "") }
    var adminToken by remember { mutableStateOf(prefs.getString("admin_token", "") ?: "") }
    var tab by remember { mutableStateOf(0) }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var prediction by remember { mutableStateOf<Prediction?>(null) }
    var matches by remember { mutableStateOf<List<String>>(emptyList()) }
    var stats by remember { mutableStateOf<JSONObject?>(null) }
    var info by remember { mutableStateOf("Укажи адрес backend-сервера в настройках") }

    suspend fun load() {
        if (server.isBlank()) { info = "Сначала укажи адрес backend-сервера"; return }
        loading = true; error = ""
        try {
            prediction = Api.latest(server)
            matches = Api.today(server)
            stats = Api.stats(server)
            info = if (prediction == null) "На сегодня подтверждённого прогноза пока нет" else "Данные обновлены"
        } catch (e: Exception) { error = e.message ?: "Не удалось подключиться"; info = "Нет соединения с сервером" }
        loading = false
    }

    MaterialTheme(colorScheme = darkColorScheme(
        primary = Blue, background = Navy, surface = Panel, onBackground = Color.White,
        onSurface = Color.White, secondary = Muted
    )) {
        Scaffold(containerColor = Navy, bottomBar = {
            NavigationBar(containerColor = Panel) {
                NavigationBarItem(selected = tab == 0, onClick = { tab = 0 }, icon = { Icon(Icons.Default.SportsHockey, null) }, label = { Text("Прогноз") })
                NavigationBarItem(selected = tab == 1, onClick = { tab = 1 }, icon = { Icon(Icons.Default.CalendarMonth, null) }, label = { Text("Матчи") })
                NavigationBarItem(selected = tab == 2, onClick = { tab = 2 }, icon = { Icon(Icons.Default.BarChart, null) }, label = { Text("Статистика") })
                NavigationBarItem(selected = tab == 3, onClick = { tab = 3 }, icon = { Icon(Icons.Default.Settings, null) }, label = { Text("Настройки") })
            }
        }) { padding ->
            Column(Modifier.fillMaxSize().padding(padding).padding(18.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Default.AcUnit, null, tint = Blue, modifier = Modifier.size(30.dp))
                    Spacer(Modifier.width(10.dp))
                    Column {
                        Text("KeshaKHL", fontSize = 25.sp, fontWeight = FontWeight.Black)
                        Text("АНАЛИТИКА КХЛ • ЕЖЕДНЕВНЫЙ ПРОГНОЗ", fontSize = 9.sp, color = Muted, letterSpacing = 1.sp)
                    }
                    Spacer(Modifier.weight(1f))
                    IconButton(onClick = { kotlinx.coroutines.MainScope().launch { load() } }) {
                        Icon(Icons.Default.Refresh, "Обновить", tint = Blue)
                    }
                }
                Spacer(Modifier.height(18.dp))
                when (tab) {
                    0 -> {
                        Text("ЛУЧШИЙ ПРОГНОЗ ДНЯ", color = Blue, fontWeight = FontWeight.Bold, fontSize = 12.sp)
                        Spacer(Modifier.height(10.dp))
                        if (loading) LinearProgressIndicator(Modifier.fillMaxWidth())
                        if (prediction == null) {
                            Card(colors = CardDefaults.cardColors(containerColor = Panel), shape = RoundedCornerShape(18.dp)) {
                                Column(Modifier.padding(18.dp)) {
                                    Text(if (error.isNotBlank()) "Сервер недоступен" else "Пока нет прогноза", fontSize = 20.sp, fontWeight = FontWeight.Bold)
                                    Spacer(Modifier.height(8.dp))
                                    Text(error.ifBlank { info }, color = Muted)
                                    Spacer(Modifier.height(14.dp))
                                    Button(onClick = { kotlinx.coroutines.MainScope().launch { load() } }) { Text("Проверить") }
                                }
                            }
                        } else {
                            val p = prediction!!
                            Card(colors = CardDefaults.cardColors(containerColor = Panel), shape = RoundedCornerShape(18.dp)) {
                                Column(Modifier.padding(18.dp)) {
                                    Text(p.date, color = Muted, fontSize = 12.sp)
                                    Spacer(Modifier.height(8.dp))
                                    Text(p.match, fontSize = 21.sp, fontWeight = FontWeight.Bold)
                                    Spacer(Modifier.height(16.dp))
                                    Text("ПРОГНОЗ", color = Muted, fontSize = 10.sp)
                                    Text(p.market, color = Blue, fontSize = 22.sp, fontWeight = FontWeight.Bold)
                                    Spacer(Modifier.height(12.dp))
                                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                        Metric("КОЭФФИЦИЕНТ", p.odds)
                                        Metric("ВЕРОЯТНОСТЬ", p.probability)
                                    }
                                    Spacer(Modifier.height(12.dp))
                                    Text(p.reason, color = Color.White)
                                    if (p.risk.isNotBlank()) { Spacer(Modifier.height(10.dp)); Text("Риск: ${p.risk}", color = Color(0xFFFFC56B), fontSize = 12.sp) }
                                    Spacer(Modifier.height(10.dp))
                                    Text(p.status, color = Muted, fontSize = 11.sp)
                                }
                            }
                        }
                        Spacer(Modifier.height(12.dp))
                        Text(info, color = Muted, fontSize = 12.sp)
                        Text("Прогнозы не гарантируют выигрыш. Проверяй линию у букмекера.", color = Muted, fontSize = 10.sp)
                    }
                    1 -> {
                        Text("МАТЧИ ИГРОВОГО ДНЯ", color = Blue, fontWeight = FontWeight.Bold)
                        Spacer(Modifier.height(10.dp))
                        if (matches.isEmpty()) Text("Список появится после подключения backend.", color = Muted)
                        LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            items(matches) { m ->
                                Card(colors = CardDefaults.cardColors(containerColor = Panel)) {
                                    Row(Modifier.fillMaxWidth().padding(15.dp), verticalAlignment = Alignment.CenterVertically) {
                                        Icon(Icons.Default.SportsHockey, null, tint = Blue)
                                        Spacer(Modifier.width(10.dp)); Text(m, fontWeight = FontWeight.SemiBold)
                                    }
                                }
                            }
                        }
                    }
                    2 -> {
                        Text("СТАТИСТИКА ПРОГНОЗОВ", color = Blue, fontWeight = FontWeight.Bold)
                        Spacer(Modifier.height(12.dp))
                        val s = stats
                        if (s == null) {
                            Text("Подключи backend и обнови данные.", color = Muted)
                        } else {
                            val roi = if (s.isNull("roi")) "—" else String.format("%.1f%%", s.optDouble("roi") * 100)
                            val rate = if (s.isNull("win_rate")) "—" else String.format("%.1f%%", s.optDouble("win_rate") * 100)
                            Card(colors = CardDefaults.cardColors(containerColor = Panel), shape = RoundedCornerShape(18.dp)) {
                                Column(Modifier.fillMaxWidth().padding(18.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                        Metric("ВСЕГО ПРОГНОЗОВ", s.optString("predictions", "0"))
                                        Metric("РАССЧИТАНО", s.optString("settled", "0"))
                                    }
                                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                        Metric("ПОБЕДЫ", s.optString("wins", "0"))
                                        Metric("ПОРАЖЕНИЯ", s.optString("losses", "0"))
                                    }
                                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                        Metric("ПРОХОДИМОСТЬ", rate)
                                        Metric("ROI", roi)
                                    }
                                    Text("Статистика строится только по результатам, вручную подтверждённым как выигрыш, проигрыш или возврат.", color = Muted, fontSize = 11.sp)
                                }
                            }
                        }
                        Spacer(Modifier.height(12.dp))
                        Button(onClick = { kotlinx.coroutines.MainScope().launch { load() } }, modifier = Modifier.fillMaxWidth()) { Text("Обновить статистику") }
                    }
                    else -> {
                        Text("ПОДКЛЮЧЕНИЕ", color = Blue, fontWeight = FontWeight.Bold)
                        Spacer(Modifier.height(12.dp))
                        Text("Адрес backend-сервера", color = Muted, fontSize = 12.sp)
                        OutlinedTextField(value = server, onValueChange = { server = it }, modifier = Modifier.fillMaxWidth(), placeholder = { Text("https://your-server.ru") }, singleLine = true, label = { Text("URL сервера") })
                        Spacer(Modifier.height(8.dp))
                        OutlinedTextField(value = adminToken, onValueChange = { adminToken = it }, modifier = Modifier.fillMaxWidth(), placeholder = { Text("Секретный токен backend") }, singleLine = true, label = { Text("Токен администратора") })
                        Spacer(Modifier.height(8.dp))
                        Button(onClick = {
                            prefs.edit().putString("server_url", server.trim()).putString("admin_token", adminToken.trim()).apply()
                            scheduleDailyRefresh(context)
                            kotlinx.coroutines.MainScope().launch { load() }
                        }, modifier = Modifier.fillMaxWidth()) { Text("Сохранить и подключить") }
                        Spacer(Modifier.height(18.dp))
                        Text("Автообновление", fontWeight = FontWeight.Bold)
                        Text("Приложение запрашивает обновление у сервера раз в сутки при наличии интернета. Сам ежедневный прогноз и сбор статистики выполняются на backend.", color = Muted, fontSize = 12.sp)
                        Spacer(Modifier.height(18.dp))
                        Text("Стратегия", fontWeight = FontWeight.Bold)
                        Text("В проект включён полный KHLPRO v5: коэффициент строго выше 1.58 и не выше 5.00; сравнение всех разрешённых рынков; один обоснованный прогноз в день; без автоматического выбора ТМ 4.5.", color = Muted, fontSize = 12.sp)
                    }
                }
            }
        }
    }
}

@Composable
fun Metric(label: String, value: String) {
    Column {
        Text(label, color = Muted, fontSize = 9.sp)
        Text(value.ifBlank { "—" }, fontSize = 20.sp, fontWeight = FontWeight.Bold)
    }
}
