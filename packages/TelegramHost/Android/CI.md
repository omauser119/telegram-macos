# Официальный Telegram Loom для Android: сборка форка

База приложения не заменена: `LoomHostActivity → libloomhost.so (gpui/WGPU)
→ telegram_android_main в libTelegram.so → TelegramStart`. Движок использует
штатные Postbox, TelegramCore и Rust MTProto. Devkit IME demo, старый LoomStudio,
TDLib и примеры не являются этим приложением. Наличие workflow, компиляция DEX
или прохождение проверки ресурсов по отдельности не доказывают запуск клиента.

## GitHub Actions

Включить Actions **в форке**, выбрать **Android · Telegram Loom → Run workflow**
для ветки с этими файлами. Только push в `loom-android` или полностью подготовленную ветку `loom-android-build-<upstream SHA>` запускает сборку автоматически;
исходная ветка `loom` и промежуточные ветки сами её не запускают. Если форк создан с другой основной веткой,
первый workflow_dispatch станет доступен, когда файл окажется в основной ветке;
push в такую ветку не требует ручного dispatch. Каждая новая сборка фиксирует актуальную ревизию upstream на момент подготовки и сохраняет предыдущую ветку. Права токена
только на чтение, учетные данные не сохраняются. Signing, сервер и Apple SDK
не требуются: собирается тестовая подпись Android для установки на своё устройство.
Закрытый signing key владельца в артефакт, кэш или исходники не попадает.
Разные чистые раннеры используют разные временные debug-сертификаты: для обновления
без удаления аккаунта используйте свою стабильную подпись при частной локальной сборке.
Публичный CI не принимает пользовательские API ID/hash, данные аккаунтов или ключи.

- **renderer**: собирает ровно закреплённый ARM64 Loom host и проверяет экспорт ABI.
- **engine**: одновременно готовит исходники Telegram Engine, Lean bindings и настоящий
  `libclient_native.a`. Точная публичная замена недоступного gitlink указана в
  `tools/android/engine-inputs.lock`.
- **app**: компилирует Swift-клиент, пакует Android-ресурсы, все SwiftPM bundles,
  DEX и замыкание native-зависимостей. Готовый APK появляется только если его
  подпись, ARM64 ELF, входные символы и три настоящих ресурса экранов проверены. `app.tar` сжимается DEFLATE; невыделяемая `.swift_ast` удаляется только после проверки сегментов ELF.
  В артефакте `Telegram-Loom-Android-arm64-<commit>`: `TelegramAndroid.apk`,
  `.sha256` и `size-report.json` (сжатые/установленные размеры и крупнейшие ресурсы).

По умолчанию применяется **ubuntu-24.04**. Конкретный объём свободной памяти,
ядер и диска, а также число рабочих процессов видны в логе. Для публичного
стандартного x64 [GitHub указывает](https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job)
4 CPU, 16 GB памяти и 14 GB SSD. Это не безлимитный блок ресурсов. При нехватке
диска **только на одноразовой GitHub VM** освобождаются неиспользуемые штатные
.NET/Haskell/CodeQL. Неизменённые рендерер и staged engine восстанавливаются
раздельно, Swift — инкрементально. При новом push устаревшая сборка отменяется.
Платный larger runner никогда не выбирается автоматически: владелец сам создаёт
**Ubuntu 24.04 x64** runner, записывает его метку в переменную `LOOM_LARGER_RUNNER`
и отдельно включает опцию в ручном запуске.

## Локально (Linux x64 или macOS)

1. Нужны Swift 6.4.4 RELEASE и matching Swift Android SDK, Android NDK r28c,
   Android SDK platform/build-tools 36, JDK 21, Rust 1.100.0 с target
   `aarch64-linux-android`, cargo-ndk 4.1.2, Python 3.11+ (Pillow на Linux).
   Linux CI проверяет SHA256 этих Swift-архивов в `tools/android/ci-tools.sh`.
2. `export ENGINE="$PWD/.build/android-engine"`. Выполнить
   `tools/android/prepare-host.sh`, `tools/android/prepare-fonts.sh`,
   `git -c url.https://github.com/.insteadOf=git@github.com: submodule update --init --depth 1 -- third-party/widget-sandbox`,
   `tools/android/engine-prepare.sh`. Не включать `LOOM_ANDROID`: это другой,
   демонстрационный target. При нестандартном SDK укажите `LOCAL_SWIFT_SDKS` и
   `SWIFT_RUNTIME`. Android инструменты через `ANDROID_HOME`, `ANDROID_NDK_HOME`.
3. `COMPACT_BUILD=1 packages/TelegramHost/Android/build.sh`. APK и отчёт
   появятся в `packages/TelegramHost/.build/android/` (переопределяется `SCRATCH`).
   Для собственных Telegram developer credentials upstream поддерживает частную
   локальную упаковку с TELEGRAM_API_ID / TELEGRAM_API_HASH. Эти значения попадают
   в Info.plist APK: не загружать такой APK публично. Без ввода настоящего
   номера/кода не заявляется, что реальный аккаунт вошёл на сервер.
4. `adb install -r TelegramAndroid.apk`, затем
   `adb shell am start -W -n org.telegram.loom.preview/org.telegram.loom.android.LoomHostActivity`.
   На физическом устройстве проверьте холодный запуск с системной ночной темой,
   показ клавиатуры, поворот, отправку в «Избранное» и открытие фотографии.
   Скриншоты, пользовательские номера и коды не загружаются в CI.

## Видимая правка

На API 28–30 starting window и на API 31+ splash теперь получают дневной/ночной
фон, совпадающий с первым окном официального Android host; цвет системных значков
также следует теме до загрузки Swift. При первом создании окна контроллер
системных панелей может ещё не быть привязан к View: учитываем этот случай и
проверяем актуальную тему, когда он появляется.

Офлайн-проверка: `python3 -B packages/TelegramHost/Android/test_host.py -v`.
Проверяются AAPT2 resource table (day/night и API 31), компиляция реального Java
host в DEX и отрицательные ABI/ресурсные тесты. Это не отдаёт тестовый APK за
клиент, не делает скриншоты и не заменяет проверку на Android.
