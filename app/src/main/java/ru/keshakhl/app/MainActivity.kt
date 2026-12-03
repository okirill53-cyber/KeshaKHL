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

import kotlinx.coroutines.launch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject


private val Navy = Color(0xFF071321)
private val Panel = Color(0xFF112338)
private val Blue = Color(0xFF35A8FF)
private val Muted = Color(0xFF9FB2C8)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
                setContent { KeshaKHLApp(this) }
    }
}

data class Prediction(
    val match: String, val date: String, val market: String, val odds: String,
    val probability: String, val reason: String, val risk: String, val status: String
)

data class SourceStatus(
    val name: String, val status: String, val records: String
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
    suspend fun latest(base: String): Prediction? {
        val raw = get(base.trimEnd('/') + "/api/prediction-latest.json")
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
        return JSONObject(get(base.trimEnd('/') + "/api/stats.json"))
    }
    suspend fun sources(base: String): Pair<String, List<SourceStatus>> {
        val root = JSONObject(get(base.trimEnd('/') + "/api/sources-status.json"))
        val arr = root.optJSONArray("sources")
        val list = if (arr == null) emptyList() else (0 until arr.length()).mapNotNull { i ->
            val item = arr.optJSONObject(i) ?: return@mapNotNull null
            SourceStatus(
                item.optString("name", "Источник"),
                item.optString("status", "unknown"),
                item.optString("record_count", "—")
            )
        }
        return Pair(root.optString("updated_at", ""), list)
    }
    suspend fun today(base: String): List<String> {
        val raw = get(base.trimEnd('/') + "/api/today.json")
        val arr = JSONObject(raw).optJSONArray("matches") ?: return emptyList()
        return (0 until arr.length()).map { arr.optJSONObject(it)?.optString("name") ?: "" }.filter { it.isNotBlank() }
    }
}

@Composable
fun KeshaKHLApp(context: Context) {
    val prefs = remember { context.getSharedPreferences("khl", Context.MODE_PRIVATE) }
    var server by remember { mutableStateOf(prefs.getString("server_url", "https://raw.githubusercontent.com/okirill53-cyber/KeshaKHL/main/docs") ?: "https://raw.githubusercontent.com/okirill53-cyber/KeshaKHL/main/docs") }
    var tab by remember { mutableStateOf(0) }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var prediction by remember { mutableStateOf<Prediction?>(null) }
    var matches by remember { mutableStateOf<List<String>>(emptyList()) }
    var stats by remember { mutableStateOf<JSONObject?>(null) }
    var sourceStatuses by remember { mutableStateOf<List<SourceStatus>>(emptyList()) }
    var dataUpdatedAt by remember { mutableStateOf("") }
    var info by remember { mutableStateOf("Загружаю расписание КХЛ…") }
    val scope = rememberCoroutineScope()

    suspend fun load() {
        if (server.isBlank()) { info = "Не задан адрес публичных данных"; return }
        loading = true; error = ""
        try {
            prediction = Api.latest(server)
            matches = Api.today(server)
            stats = Api.stats(server)
            val sourceData = Api.sources(server)
            dataUpdatedAt = sourceData.first
            sourceStatuses = sourceData.second
            info = if (prediction == null) "На сегодня подтверждённого прогноза пока нет" else "Данные обновлены"
        } catch (e: Exception) { error = e.message ?: "Не удалось подключиться"; info = "Нет соединения с сервером" }
        loading = false
    }

    LaunchedEffect(Unit) { load() }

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
                    IconButton(onClick = { scope.launch { load() } }) {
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
                                    Button(onClick = { scope.launch { load() } }) { Text("Проверить") }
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
                        if (matches.isEmpty()) Text("На эту дату в расписании нет матчей.", color = Muted)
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
                        Button(onClick = { scope.launch { load() } }, modifier = Modifier.fillMaxWidth()) { Text("Обновить статистику") }
                    }
                    else -> {
                        Text("ПОДКЛЮЧЕНИЕ", color = Blue, fontWeight = FontWeight.Bold)
                        Spacer(Modifier.height(12.dp))
                        Text("Адрес публичных данных GitHub", color = Muted, fontSize = 12.sp)
                        OutlinedTextField(value = server, onValueChange = { server = it }, modifier = Modifier.fillMaxWidth(), placeholder = { Text("https://your-server.ru") }, singleLine = true, label = { Text("URL сервера") })
                        Spacer(Modifier.height(8.dp))
                        Button(onClick = {
                            prefs.edit().putString("server_url", server.trim()).apply()
                            scope.launch { load() }
                        }, modifier = Modifier.fillMaxWidth()) { Text("Сохранить и подключить") }
                        Spacer(Modifier.height(18.dp))
                        Text("Автообновление", fontWeight = FontWeight.Bold)
                        Text("GitHub Actions обновляет открытые данные каждые три часа. Приложение читает JSON-файлы напрямую из GitHub Pages; VPS не используется.", color = Muted, fontSize = 12.sp)
                        if (dataUpdatedAt.isNotBlank()) {
                            Spacer(Modifier.height(8.dp))
                            Text("Последнее обновление: $dataUpdatedAt", color = Muted, fontSize = 11.sp)
                        }
                        Spacer(Modifier.height(12.dp))
                        Text("Состояние источников", fontWeight = FontWeight.Bold)
                        if (sourceStatuses.isEmpty()) {
                            Text("Статусы источников пока не загружены.", color = Muted, fontSize = 12.sp)
                        } else {
                            sourceStatuses.forEach { source ->
                                Card(
                                    modifier = Modifier.fillMaxWidth().padding(vertical = 3.dp),
                                    colors = CardDefaults.cardColors(containerColor = Panel)
                                ) {
                                    Row(
                                        Modifier.fillMaxWidth().padding(10.dp),
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Column(Modifier.weight(1f)) {
                                            Text(source.name, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                                            if (source.records.isNotBlank() && source.records != "—") {
                                                Text("Записей: " + source.records, color = Muted, fontSize = 10.sp)
                                            }
                                        }
                                        val statusLabel = when (source.status) {
                                            "ok" -> "Работает"
                                            "error" -> "Ошибка"
                                            "catalogued_not_connected" -> "Не подключён"
                                            else -> source.status
                                        }
                                        Text(
                                            statusLabel,
                                            color = when (source.status) {
                                                "ok" -> Color(0xFF72D6A0)
                                                "error" -> Color(0xFFFF7777)
                                                else -> Muted
                                            },
                                            fontSize = 10.sp
                                        )
                                    }
                                }
                            }
                        }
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
