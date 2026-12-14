# Проверка локального импорта

Интеграционный тест создаёт временную папку с синтетическими файлами, запускает локальный HTTP-сервер и Chromium. Файлы Warcraft III не требуются. Тест проверяет выбор и очистку папки, синхронное чтение двоичных данных, локальные ошибки 404, base64 и DDS fallback, работу в подпути и сохранение при перезагрузке. Кампанию он не проверяет.

Нужны Node.js, `playwright-core` и совместимая сборка Chromium. Например, зависимости можно установить отдельно, не меняя дерево проекта:

```sh
mkdir -p /tmp/wc3-test-tools
npm install --prefix /tmp/wc3-test-tools playwright
PLAYWRIGHT_CORE_MODULE="file:///tmp/wc3-test-tools/node_modules/playwright-core/index.mjs" \
  CHROMIUM_EXECUTABLE="/путь/к/chromium" node tests/local-resources-smoke.mjs
```

Если браузер Playwright установлен в стандартное расположение, `CHROMIUM_EXECUTABLE` можно не задавать. `CHROMIUM_NO_SANDBOX=1` отключает sandbox Chromium; используйте только если он недоступен в тестовой среде.
