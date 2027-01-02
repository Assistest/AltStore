#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在编译 AltStore Classic 前按词典注入简体中文文案，避免直接污染上游源码以便同步。"""

import argparse
import json
import pathlib
import plistlib
import re
import sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

ROOT = pathlib.Path(__file__).resolve().parent.parent
DICT_PATH = pathlib.Path(__file__).resolve().parent / "translations.json"

PH_RE = re.compile(r'%(?:\d+\$)?(?:ll|l|h)?[@diuoxXfFeEgGcCsSp%]')
NSLOC_RE = re.compile(r'(NSLocalizedString\(\s*")((?:[^"\\]|\\.)*)(")')
STRLOC_RE = re.compile(r'(String\(\s*localized:\s*")((?:[^"\\]|\\.)*)(")')

# 多行 NSLocalizedString("""...""") 精确替换（用于 App IDs 说明等）
MULTILINE_REPLACEMENTS = [
    (
        'Each app and app extension installed with AltStore must register an App ID with Apple. Apple limits non-developer Apple IDs to 10 App IDs at a time.\n\n            **App IDs can\'t be deleted**, but they do expire after one week. AltStore will automatically renew App IDs for all active apps once they\'ve expired.',
        '通过 AltStore 安装的每个 App 和 App 扩展都必须向 Apple 注册一个 App ID。Apple 限制免费 Apple ID 同时最多拥有 10 个 App ID。\n\n            **App ID 无法手动删除**，但会在一周后自动过期。过期后，AltStore 会自动为所有已激活的 App 续订 App ID。',
    ),
    (
        'Each app and app extension installed with AltStore must register an App ID with Apple.\n            \n            App IDs for paid developer accounts never expire, and there is no limit to how many you can create.',
        '通过 AltStore 安装的每个 App 和 App 扩展都必须向 Apple 注册一个 App ID。\n            \n            付费开发者账号的 App ID 永不过期，且没有数量上限。',
    ),
]

# SwiftUI 界面文件精确替换（仅作用于 RemoteAltServer* 3 个纯界面文件）
SWIFTUI_TARGET_FILES = {
    "AltStore/Settings/RemoteAltServerSetupView.swift": [
        ('title: "Remote AltServer",', 'title: "远程 AltServer",'),
        ('subtitle: "Use AltStore without a computer. Set up once, then sideload from anywhere."', 'subtitle: "无需电脑也能使用 AltStore。只需设置一次，随时随地侧载。"'),
        ('Text("Takes about 2 minutes.")', 'Text("约需 2 分钟。")'),
        ('SwiftUI.Button("Begin Setup")', 'SwiftUI.Button("开始设置")'),
        ('title: "Connect to Computer",', 'title: "连接到电脑",'),
        ('subtitle: "Plug this device into your computer with a cable, then open AltServer."', 'subtitle: "请用数据线将此设备连接到电脑，然后打开 AltServer。"'),
        ('Text("Tap \'Trust\' when prompted.")', 'Text("提示时轻点“信任”。")'),
        ('idleTitle: "Pair with AltServer",', 'idleTitle: "与 AltServer 配对",'),
        ('waitingTitle: "Connecting to AltServer…"', 'waitingTitle: "正在连接 AltServer…"'),
        ('title: "Pair in Settings",', 'title: "在“设置”中配对",'),
        ('subtitle: "Go to Privacy & Security > Developer Mode, then tap \'Pair with AltStore\'."', 'subtitle: "前往“隐私与安全性”>“开发者模式”，然后轻点“与 AltStore 配对”。"'),
        ('Text("Enter passcode when prompted.")', 'Text("提示时输入锁屏密码。")'),
        ('SwiftUI.Button("Open Settings")', 'SwiftUI.Button("打开设置")'),
        ('idleTitle: "Start Pairing",', 'idleTitle: "开始配对",'),
        ('waitingTitle: "Waiting to Pair…"', 'waitingTitle: "等待配对…"'),
        ('title: "Install LocalDevVPN",', 'title: "安装 LocalDevVPN",'),
        ('subtitle: "Remote AltServer requires LocalDevVPN to sideload apps."', 'subtitle: "远程 AltServer 需要 LocalDevVPN 才能侧载 App。"'),
        ('Connected"), color: .green', '已连接"), color: .green'),
        ('SwiftUI.Button("Continue")', 'SwiftUI.Button("继续")'),
        ('SwiftUI.Button("Get LocalDevVPN")', 'SwiftUI.Button("获取 LocalDevVPN")'),
        ('SwiftUI.Button("Not Now")', 'SwiftUI.Button("暂不")'),
        ('title: "Setup Complete",', 'title: "设置完成",'),
        ('subtitle: "Remote AltServer needs two things whenever you sideload:"', 'subtitle: "侧载时，远程 AltServer 需要以下两项保持开启："'),
        ('Text("Your device reaches AltServer over Wi-Fi, so keep it turned on.")', 'Text("设备需要通过 Wi-Fi 与本地服务通信，请保持开启。")'),
        ('Text("Connect to LocalDevVPN while sideloading apps.")', 'Text("侧载或续签 App 时请连接 LocalDevVPN。")'),
        ('SwiftUI.Button("Finish")', 'SwiftUI.Button("完成")'),
        ('.alert("Unable to Pair",', '.alert("无法配对",'),
        ('SwiftUI.Button("OK",', 'SwiftUI.Button("好",'),
        ('SwiftUI.Button("Cancel")', 'SwiftUI.Button("取消")'),
    ],
    "AltStore/Settings/RemoteAltServerSetupComponents.swift": [
        ('case .paired: "Paired"', 'case .paired: "已配对"'),
    ],
    "AltStore/Settings/RemoteAltServerView.swift": [
        ('LabeledContent("Status")', 'LabeledContent("状态")'),
        ('Text(isConnected ? "Connected" : "Not Connected")', 'Text(isConnected ? "已连接" : "未连接")'),
        ('Section("Popular")', 'Section("常用服务器")'),
        ('Section("Custom")', 'Section("自定义")'),
        ('Text("Reset Remote AltServer")', 'Text("重置远程 AltServer")'),
        ('.confirmationDialog("Are you sure you want to reset Remote AltServer?",', '.confirmationDialog("确定要重置远程 AltServer 吗？",'),
        ('SwiftUI.Button("Reset",', 'SwiftUI.Button("重置",'),
        ('Text("You\'ll need to go through setup again to use it.")', 'Text("重置后需要重新进行设置才能使用。")'),
        ('.alert("Couldn\'t select server",', '.alert("无法选择服务器",'),
        ('SwiftUI.Button("OK",', 'SwiftUI.Button("好",'),
    ],
}


def validate_placeholders(en2zh):
    """确保每条译文的格式化占位符与原文一致，防止运行时崩溃。"""
    bad = []
    for src, dst in en2zh.items():
        if sorted(PH_RE.findall(src)) != sorted(PH_RE.findall(dst)):
            bad.append((src, dst))
    if bad:
        print(f"占位符校验失败（{len(bad)} 条）：", file=sys.stderr)
        for src, dst in bad[:10]:
            print(f"  SRC={src!r}  DST={dst!r}", file=sys.stderr)
        sys.exit(1)


def swift_unescape(s):
    return (
        s.replace(r"\\", "\x00BS\x00")
        .replace(r"\n", "\n")
        .replace(r"\t", "\t")
        .replace(r'\"', '"')
        .replace(r"\'", "'")
        .replace("\x00BS\x00", "\\")
    )


def swift_escape(s):
    return (
        s.replace("\\", r"\\")
        .replace('"', r'\"')
        .replace("\n", r"\n")
        .replace("\t", r"\t")
    )


def xml_attr_escape(s):
    return escape(s, {'"': "&quot;"}).replace("\n", "&#xA;")


def patch_ui_file(path, en2zh, dry_run):
    """仅替换 storyboard/xib 中的纯展示文本属性，不改动 XML 结构与约束。"""
    raw = path.read_text(encoding="utf-8")
    tree = ET.fromstring(raw)
    replacements = []

    def queue_attr(elem_tag, attr_name, old_val):
        new_val = en2zh.get(old_val)
        if not new_val or new_val == old_val:
            return
        old_xml = f'{attr_name}="{xml_attr_escape(old_val)}"'
        new_xml = f'{attr_name}="{xml_attr_escape(new_val)}"'
        # 同时兼容未将换行编码为 &#xA; 的写法
        replacements.append((old_xml, new_xml))
        if "\n" in old_val:
            old_alt = f'{attr_name}="{escape(old_val, {chr(34): "&quot;"})}"'
            if old_alt != old_xml:
                replacements.append((old_alt, new_xml))

    for elem in tree.iter():
        tag = elem.tag
        if tag in ("label", "textView") and "text" in elem.attrib:
            queue_attr(tag, "text", elem.attrib["text"])
        elif tag in ("navigationItem", "tabBarItem", "barButtonItem", "viewController") and "title" in elem.attrib:
            queue_attr(tag, "title", elem.attrib["title"])
        elif tag == "tableViewSection":
            for k in ("headerTitle", "footerTitle"):
                if k in elem.attrib:
                    queue_attr(tag, k, elem.attrib[k])
        elif tag in ("buttonConfiguration", "state") and "title" in elem.attrib:
            queue_attr(tag, "title", elem.attrib["title"])
        elif tag == "textField" and "placeholder" in elem.attrib:
            queue_attr(tag, "placeholder", elem.attrib["placeholder"])
        elif tag == "string" and elem.attrib.get("key") == "text" and elem.text:
            new_val = en2zh.get(elem.text)
            if new_val and new_val != elem.text:
                old_seg = f'<string key="text">{escape(elem.text)}</string>'
                new_seg = f'<string key="text">{escape(new_val)}</string>'
                replacements.append((old_seg, new_seg))

    count = 0
    updated = raw
    for old, new in dict.fromkeys(replacements):
        if old in updated:
            count += updated.count(old)
            updated = updated.replace(old, new)

    if count:
        # 回读校验 XML 合法性
        ET.fromstring(updated)
        if not dry_run:
            path.write_text(updated, encoding="utf-8")
    return count


def patch_swift_file(path, en2zh, dry_run):
    """仅替换 NSLocalizedString 的第一个参数字面量，避免误改业务逻辑字符串。"""
    raw = path.read_text(encoding="utf-8", errors="ignore")
    count = 0

    def repl(match):
        nonlocal count
        prefix, body, suffix = match.groups()
        # 跳过包含 Swift 字符串插值 \(...) 的字面量，以免破坏表达式
        if r"\(" in body:
            return match.group(0)
        en = swift_unescape(body)
        zh = en2zh.get(en)
        if not zh or zh == en:
            return match.group(0)
        count += 1
        return f"{prefix}{swift_escape(zh)}{suffix}"

    updated = NSLOC_RE.sub(repl, raw)
    updated = STRLOC_RE.sub(repl, updated)
    # 处理多行 NSLocalizedString("""...""")
    if "AppIDsViewController.swift" in path.name:
        for old_ml, new_ml in MULTILINE_REPLACEMENTS:
            if old_ml in updated:
                updated = updated.replace(old_ml, new_ml)
                count += 1
    # 处理纯 SwiftUI 界面文件
    rel = str(path.relative_to(ROOT)).replace("\\", "/")
    if rel in SWIFTUI_TARGET_FILES:
        for old_ui, new_ui in SWIFTUI_TARGET_FILES[rel]:
            if old_ui in updated:
                count += updated.count(old_ui)
                updated = updated.replace(old_ui, new_ui)
    if count and not dry_run:
        path.write_text(updated, encoding="utf-8")
    return count


def patch_info_plist(path, en2zh, dry_run):
    """替换 Info.plist 中面向用户的权限描述与长按快捷菜单文案。"""
    data = plistlib.loads(path.read_bytes())
    count = 0

    desc = data.get("NSLocalNetworkUsageDescription")
    if isinstance(desc, str) and desc in en2zh:
        data["NSLocalNetworkUsageDescription"] = en2zh[desc]
        count += 1

    for item in data.get("UIApplicationShortcutItems", []):
        for key in ("UIApplicationShortcutItemTitle", "UIApplicationShortcutItemSubtitle"):
            val = item.get(key)
            if isinstance(val, str) and val in en2zh:
                item[key] = en2zh[val]
                count += 1

    if count and not dry_run:
        path.write_bytes(plistlib.dumps(data))
        # 回读确认 plist 可正常解析
        plistlib.loads(path.read_bytes())
    return count


def patch_xcode16_compat(root, dry_run):
    """兼容 Xcode 16.4：将无用的 import Playgrounds 用 canImport 包裹，避免编译失败。"""
    target = root / "AltStore" / "Extensions" / "TaskGroup+Collated.swift"
    if not target.exists():
        return 0
    raw = target.read_text(encoding="utf-8")
    if "#if canImport(Playgrounds)" in raw or "\nimport Playgrounds\n" not in raw:
        return 0
    updated = raw.replace(
        "\nimport Playgrounds\n",
        "\n#if canImport(Playgrounds)\nimport Playgrounds\n#endif\n",
        1,
    )
    if not dry_run:
        target.write_text(updated, encoding="utf-8")
    return 1


def patch_database_migration_guard(root, dry_run):
    """防止无 App Group 时 legacy 与目标路径相同导致 replaceItemAt 报 POSIX 22。"""
    target = root / "AltStoreCore" / "Model" / "DatabaseManager.swift"
    if not target.exists():
        return 0
    raw = target.read_text(encoding="utf-8")
    old = 'if FileManager.default.fileExists(atPath: previousAppsDirectoryURL.path, isDirectory: nil)'
    new = 'if previousAppsDirectoryURL.standardizedFileURL != appsDirectoryURL.standardizedFileURL && FileManager.default.fileExists(atPath: previousAppsDirectoryURL.path, isDirectory: nil)'
    if old not in raw or new in raw:
        return 0
    updated = raw.replace(old, new, 1)
    old_db = 'if FileManager.default.fileExists(atPath: previousDatabaseURL.path)'
    new_db = 'if previousDatabaseURL.standardizedFileURL != databaseURL.standardizedFileURL && FileManager.default.fileExists(atPath: previousDatabaseURL.path)'
    if old_db in updated and new_db not in updated:
        updated = updated.replace(old_db, new_db, 1)
    if not dry_run:
        target.write_text(updated, encoding="utf-8")
    return 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="仅统计命中数，不修改文件")
    args = parser.parse_args()

    en2zh = json.loads(DICT_PATH.read_text(encoding="utf-8"))
    validate_placeholders(en2zh)

    compat_hits = patch_xcode16_compat(ROOT, args.dry_run)
    compat_hits += patch_database_migration_guard(ROOT, args.dry_run)

    ui_hits = 0
    ui_files = 0
    for p in sorted(ROOT.rglob("*")):
        if p.suffix not in (".storyboard", ".xib"):
            continue
        rel = str(p.relative_to(ROOT)).replace("\\", "/")
        if rel.startswith(("Pods/", "Dependencies/", "AltServer/", "AltBackup/")):
            continue
        c = patch_ui_file(p, en2zh, args.dry_run)
        if c:
            ui_files += 1
            ui_hits += c

    swift_hits = 0
    swift_files = 0
    for dname in ("AltStore", "AltStoreCore"):
        dpath = ROOT / dname
        if not dpath.exists():
            continue
        for p in sorted(dpath.rglob("*.swift")):
            c = patch_swift_file(p, en2zh, args.dry_run)
            if c:
                swift_files += 1
                swift_hits += c

    plist_hits = 0
    plist_path = ROOT / "AltStore" / "Info.plist"
    if plist_path.exists():
        plist_hits = patch_info_plist(plist_path, en2zh, args.dry_run)

    mode = "DRY-RUN" if args.dry_run else "APPLIED"
    print(
        f"[{mode}] UI: {ui_hits} hits in {ui_files} files | "
        f"Swift NSLocalizedString: {swift_hits} hits in {swift_files} files | "
        f"Info.plist: {plist_hits} hits | Xcode16 compat: {compat_hits}"
    )


if __name__ == "__main__":
    main()
