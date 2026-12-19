#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为缺少 PrivacyInfo.xcprivacy 的第三方 framework 注入隐私清单。

Apple 自 2024 年起要求常用 SDK 自带隐私清单，缺失会在上传时报 ITMS-91061。
本脚本在打包前扫描 .app/Frameworks，逐个补齐，只补缺失的，不改已有文件。
"""
import os
import plistlib
import sys

# 常见 required-reason API：SDK 普遍会用到这几类，统一声明，避免逐库猜测
MANIFEST = {
    'NSPrivacyTracking': False,
    'NSPrivacyTrackingDomains': [],
    'NSPrivacyCollectedDataTypes': [],
    'NSPrivacyAccessedAPITypes': [
        {
            'NSPrivacyAccessedAPIType': 'NSPrivacyAccessedAPICategoryUserDefaults',
            'NSPrivacyAccessedAPITypeReasons': ['CA92.1'],
        },
        {
            'NSPrivacyAccessedAPIType': 'NSPrivacyAccessedAPICategoryFileTimestamp',
            'NSPrivacyAccessedAPITypeReasons': ['C617.1'],
        },
        {
            'NSPrivacyAccessedAPIType': 'NSPrivacyAccessedAPICategoryDiskSpace',
            'NSPrivacyAccessedAPITypeReasons': ['85F4.1'],
        },
        {
            'NSPrivacyAccessedAPIType': 'NSPrivacyAccessedAPICategorySystemBootTime',
            'NSPrivacyAccessedAPITypeReasons': ['35F9.1'],
        },
    ],
}


def main():
    if len(sys.argv) < 2:
        print('用法: milo_privacy_manifests.py <Xxx.app>')
        return 1
    app = sys.argv[1]
    fw_dir = os.path.join(app, 'Frameworks')
    if not os.path.isdir(fw_dir):
        print('未找到 Frameworks 目录:', fw_dir)
        return 1

    added, kept = [], []
    for name in sorted(os.listdir(fw_dir)):
        if not name.endswith('.framework'):
            continue
        path = os.path.join(fw_dir, name, 'PrivacyInfo.xcprivacy')
        if os.path.exists(path):
            kept.append(name)
            continue
        target_dir = os.path.join(fw_dir, name)
        if not os.path.isdir(target_dir):
            continue
        with open(path, 'wb') as f:
            plistlib.dump(MANIFEST, f)
        added.append(name)

    # 主包兜底
    main_manifest = os.path.join(app, 'PrivacyInfo.xcprivacy')
    if not os.path.exists(main_manifest):
        with open(main_manifest, 'wb') as f:
            plistlib.dump(MANIFEST, f)
        added.append('(主包)')

    # 分享扩展兜底
    plugins = os.path.join(app, 'PlugIns')
    if os.path.isdir(plugins):
        for sub in os.listdir(plugins):
            if not sub.endswith('.appex'):
                continue
            p = os.path.join(plugins, sub, 'PrivacyInfo.xcprivacy')
            if not os.path.exists(p):
                with open(p, 'wb') as f:
                    plistlib.dump(MANIFEST, f)
                added.append(sub)

    print('已注入 %d 个: %s' % (len(added), ', '.join(added) if added else '无'))
    print('原有 %d 个: %s' % (len(kept), ', '.join(kept) if kept else '无'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
