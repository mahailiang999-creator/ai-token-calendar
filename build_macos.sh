#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
  PIP="$ROOT/.venv/bin/pip"
else
  PY="$(command -v python3)"
  PIP="$(command -v pip3 || true)"
fi

echo "==> 1. 检查 PyInstaller..."
if ! "$PY" -c "import PyInstaller" 2>/dev/null; then
  "$PY" -m pip install pyinstaller
fi

echo "==> 2. 运行单元测试..."
QT_QPA_PLATFORM=offscreen "$PY" -m unittest discover -s tests -v

echo "==> 3. 生成 macOS 专属 .icns 应用图标..."
ICONSET_DIR="$ROOT/build/app_icon.iconset"
ICNS_PATH="$ROOT/build/app_icon.icns"
rm -rf "$ROOT/build" "$ROOT/dist" "$ROOT/release"
mkdir -p "$ICONSET_DIR"

for sz in 16 32 128 256 512; do
  sips -z "$sz" "$sz" "$ROOT/assets/app_icon.png" --out "$ICONSET_DIR/icon_${sz}x${sz}.png" >/dev/null
  sz2=$((sz * 2))
  if [ "$sz2" -le 512 ]; then
    sips -z "$sz2" "$sz2" "$ROOT/assets/app_icon.png" --out "$ICONSET_DIR/icon_${sz}x${sz}@2x.png" >/dev/null
  fi
done
iconutil -c icns "$ICONSET_DIR" -o "$ICNS_PATH"

echo "==> 4. 使用 PyInstaller 构建 AITokenCalendar.app..."
"$PY" -m PyInstaller \
  --noconfirm \
  --clean \
  --windowed \
  --name "AITokenCalendar" \
  --osx-bundle-identifier "com.aitokencalendar.widget" \
  --icon "$ICNS_PATH" \
  --add-data "assets/app_icon.png:assets" \
  --add-data "assets/app_icon.ico:assets" \
  "main.py"

APP_BUNDLE="$ROOT/dist/AITokenCalendar.app"
PLIST_PATH="$APP_BUNDLE/Contents/Info.plist"
DEFAULT_VER="$("$PY" -c "import config; print(config.APP_VERSION)")"
if [ -f "$PLIST_PATH" ]; then
  /usr/libexec/PlistBuddy -c "Delete :LSUIElement" "$PLIST_PATH" 2>/dev/null || true
  /usr/libexec/PlistBuddy -c "Add :LSUIElement bool true" "$PLIST_PATH"
  /usr/libexec/PlistBuddy -c "Delete :CFBundleShortVersionString" "$PLIST_PATH" 2>/dev/null || true
  /usr/libexec/PlistBuddy -c "Add :CFBundleShortVersionString string ${APP_VERSION:-$DEFAULT_VER}" "$PLIST_PATH"
fi

echo "==> 5. 封装标准 macOS .dmg 安装镜像..."
mkdir -p "$ROOT/release"
DMG_STAGE="$ROOT/build/dmg_stage"
rm -rf "$DMG_STAGE"
mkdir -p "$DMG_STAGE"
cp -R "$APP_BUNDLE" "$DMG_STAGE/"
ln -s /Applications "$DMG_STAGE/Applications"

ARCH="$(uname -m)"
DMG_PATH="$ROOT/release/AI-Token-Calendar-macos-${ARCH}.dmg"
hdiutil create \
  -volname "AI Token 日历小组件" \
  -srcfolder "$DMG_STAGE" \
  -ov \
  -format UDZO \
  "$DMG_PATH"

echo "打包完成！"
echo "  应用程序: $APP_BUNDLE"
echo "  安装镜像: $DMG_PATH"
