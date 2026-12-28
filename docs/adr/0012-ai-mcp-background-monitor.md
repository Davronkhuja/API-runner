# ADR 0012 — AI yordamchi, MCP server, fon monitori (v3.1.0)

**Holat:** Qabul qilingan

## Qaror
- **Sozlamalar** `workspace/integrations.json` da, collection va meta'dan alohida: eksportga tushmaydi, ruxsati 0600. Hammasi sukut bo'yicha o'chiq.
- **AI:** OpenAI bilan mos `/chat/completions` (vLLM, Ollama, LM Studio, Open WebUI), qo'shimcha kutubxonasiz `httpx`. Matn yuborishdan oldin `redact.py` orqali o'tadi. Model faqat taklif beradi: kod foydalanuvchi bosganda Tests oxiriga qo'shiladi.
- **MCP:** stdio JSON-RPC o'zimizda (`mcp_server.py`), SDK bog'liqligisiz — `.app` hajmi o'smaydi. 2026-07-28 (`server/discover`, holatsiz) va undan oldingi `initialize` oqimi. Ruxsat qoidasi (`mcp_tools.py`) so'rov yuborilishidan oldin, o'zgaruvchilar ochilgan yakuniy manzilda tekshiriladi va `pm.sendRequest` ga ham tegishli; yozuvchi so'rovda redirect'ga ergashilmaydi.
- **Fon monitori:** macOS LaunchAgent alohida jarayon ochadi. Ilova va fon xizmati bir workspace'da `flock` (`.monitor.lock`) orqali kelishadi: rejalashtiruvchi doim bitta. Fon jarayoni migratsiya qilmaydi, kod yangilansa o'zi chiqadi va launchd uni yangi kod bilan ochadi.
- **Telegram** holat o'zgarganda yuboradi (`alerted` belgisi), har yurishda emas. Yuborilmasa belgi o'zgarmaydi va keyingi yurishda qayta uriniladi.

## Rad etilganlar
- Collection'larni Git'ga sinxronlash — o'rnatgan har kimga ma'lumot ketishi mumkin.
- Yozuvchi metodlarni MCP'da prod uchun ochish — faqat test/dev host.
- Windows/Linux fon xizmati — keyinga.
