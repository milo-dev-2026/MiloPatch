# -*- coding: utf-8 -*-
"""
Milo iOS TestFlight 合规补丁（构建期执行，上下文匹配，不依赖行号）

覆盖项：
1. 移除启动/回前台自动检查更新弹窗（App Store 以外渠道更新提示会被 Guideline 2.5.2 拒绝）
2. 关于页「检查更新」改为「Milo官网」入口
3. Info.plist 写入 CFBundleShortVersionString / CFBundleVersion（与产物文件名一致）
4. Info.plist 补 ITSAppUsesNonExemptEncryption 导出合规声明
5. entitlements 收敛：去掉 development 的 aps-environment 与外部 associated-domains
6. ATS：MILO_ATS_STRICT=1 时切换为域名白名单（服务端 TLS 就绪后启用）

环境变量：
  MILO_MARKETING_VERSION  版本号，默认 2.4.27
  MILO_BUILD_NUMBER       构建号，默认取 UTC 时间戳
  MILO_ATS_STRICT         '1' 时启用严格 ATS
"""

import os
import re
import sys
import plistlib
import datetime

ROOT = os.getcwd()
INFO_PLIST = os.path.join(ROOT, 'TangSengDaoDao', 'Info.plist')
ENTITLEMENTS = os.path.join(ROOT, 'TangSengDaoDao', 'TangSengDaoDao.entitlements')
APP_DELEGATE = os.path.join(ROOT, 'TangSengDaoDao', 'AppDelegate.m')
ABOUT_VC = os.path.join(ROOT, 'Modules/WuKongBase/WuKongBase/Classes/Sections/Me/WKAboutVC.m')

MARKETING_VERSION = os.environ.get('MILO_MARKETING_VERSION', '2.4.33').strip()
BUILD_NUMBER = os.environ.get('MILO_BUILD_NUMBER', '').strip() or datetime.datetime.utcnow().strftime('%Y%m%d%H%M')
ATS_STRICT = os.environ.get('MILO_ATS_STRICT', '0').strip() == '1'

OFFICIAL_SITE = os.environ.get('MILO_OFFICIAL_URL', 'http://101.35.120.27:8080/').strip()

errors = []


def read(path):
    if not os.path.exists(path):
        errors.append('缺少文件: %s' % path)
        return None
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        return f.read()


def write(path, text):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def step(title):
    print('\n=== %s ===' % title)


# ---------------------------------------------------------------- 1 & 2
step('移除自动检查更新弹窗')
src = read(APP_DELEGATE)
if src is not None:
    hits = src.count('[self checkAppVersionOrUpdate];')
    print('找到自动更新调用 %d 处' % hits)
    if hits == 0:
        errors.append('AppDelegate.m 未找到自动更新调用，源码可能已变更')
    else:
        src = src.replace(
            '[self checkAppVersionOrUpdate];',
            '/* 合规：已移除自动更新检查，App Store 之外的分发渠道会被 Guideline 2.5.2 拒绝 */'
        )
    m = re.search(r'-\(void\)\s*checkAppVersionOrUpdate\s*\{', src)
    if not m:
        errors.append('AppDelegate.m 未找到 checkAppVersionOrUpdate 方法')
    elif 'return; // 合规：禁用版本检查' not in src:
        src = src[:m.end()] + '\n    return; // 合规：禁用版本检查' + src[m.end():]
    write(APP_DELEGATE, src)
    print('已禁用自动更新检查')

# ---------------------------------------------------------------- 2. 关于页入口
step('关于页「检查更新」改为「Milo官网」')
src = read(ABOUT_VC)
if src is not None:
    if 'LLang(@"检查更新")' in src:
        src = src.replace('LLang(@"检查更新")', 'LLang(@"Milo官网")')
        print('入口名称已改为 Milo官网')
    elif 'LLang(@"Milo官网")' in src:
        print('入口名称已是 Milo官网（跳过）')
    else:
        errors.append('WKAboutVC.m 未找到「检查更新」入口')

    if 'MILO_OFFICIAL_URL' not in src:
        anchor = '#define kAboutSectionGap'
        if anchor in src:
            src = src.replace(
                anchor,
                '#ifndef MILO_OFFICIAL_URL\n#define MILO_OFFICIAL_URL @"%s"\n#endif\n%s' % (OFFICIAL_SITE, anchor),
                1
            )
    old = '[NSURL URLWithString:@"http://101.35.120.27:8080/"]'
    if old in src:
        src = src.replace(old, '[NSURL URLWithString:MILO_OFFICIAL_URL]')
        print('官网地址已常量化')
    write(ABOUT_VC, src)

# ---------------------------------------------------------------- 3 & 4 & 6. Info.plist
step('Info.plist：版本号 / 导出合规 / ATS')
if os.path.exists(INFO_PLIST):
    with open(INFO_PLIST, 'rb') as f:
        info = plistlib.load(f)

    info['CFBundleShortVersionString'] = MARKETING_VERSION
    info['CFBundleVersion'] = BUILD_NUMBER
    print('版本号 %s (%s)' % (MARKETING_VERSION, BUILD_NUMBER))

    # 使用 SQLCipher 做本地加密 + 全程 HTTPS 传输，属可自我分类的标准加密
    info['ITSAppUsesNonExemptEncryption'] = False
    print('已写入 ITSAppUsesNonExemptEncryption = false')

    if ATS_STRICT:
        info['NSAppTransportSecurity'] = {
            'NSAllowsArbitraryLoads': False,
            'NSExceptionDomains': {
                'amap.com': {'NSIncludesSubdomains': True, 'NSExceptionAllowsInsecureHTTPLoads': True},
                'autonavi.com': {'NSIncludesSubdomains': True, 'NSExceptionAllowsInsecureHTTPLoads': True},
            },
        }
        print('ATS 已切换为严格模式（仅高德域名例外）')
    else:
        ats = info.get('NSAppTransportSecurity') or {}
        ats['NSAllowsArbitraryLoads'] = True
        info['NSAppTransportSecurity'] = ats
        print('ATS 保持现状（服务端仍为 http://IP:8090，收紧会直接断网）')

    with open(INFO_PLIST, 'wb') as f:
        plistlib.dump(info, f, fmt=plistlib.FMT_XML, sort_keys=False)

# ---------------------------------------------------------------- 5. entitlements
step('entitlements 收敛')
if os.path.exists(ENTITLEMENTS):
    with open(ENTITLEMENTS, 'rb') as f:
        ent = plistlib.load(f)
    removed = []
    if 'aps-environment' in ent:
        removed.append('aps-environment=%s' % ent.pop('aps-environment'))
    if 'com.apple.developer.associated-domains' in ent:
        ent.pop('com.apple.developer.associated-domains')
        removed.append('associated-domains')
    with open(ENTITLEMENTS, 'wb') as f:
        plistlib.dump(ent, f, fmt=plistlib.FMT_XML, sort_keys=False)
    print('移除: %s' % (', '.join(removed) if removed else '无（已是干净状态）'))
    print('剩余: %s' % (list(ent.keys()) or '空'))
else:
    errors.append('缺少 entitlements 文件')

# ---------------------------------------------------------------- 7. 登录错误提示友好化
step('登录错误提示友好化（原始 JSON → 中文提示）')
HUD_SRC = os.path.join(ROOT, 'Modules/WuKongBase/WuKongBase/Classes/Services/Category/UIView+WKCommon.m')
MILO_FRIENDLY = '''static NSString *MiloFriendlyError(NSString *text) {
    if (![text isKindOfClass:[NSString class]] || text.length == 0) {
        return @"操作失败，请稍后重试";
    }
    NSString *t = text;
    // 服务端错误体为原始 JSON 时，取出 msg 字段并还原 \\uXXXX 转义
    if ([t hasPrefix:@"{"]) {
        NSData *d = [t dataUsingEncoding:NSUTF8StringEncoding];
        NSDictionary *j = [NSJSONSerialization JSONObjectWithData:d options:0 error:nil];
        if ([j isKindOfClass:[NSDictionary class]]) {
            id m = j[@"msg"] ?: j[@"message"];
            if ([m isKindOfClass:[NSString class]] && [m length] > 0) {
                t = m;
            }
        }
    }
    if ([t containsString:@"临时锁定"] || [t containsString:@"频繁"] || [t containsString:@"请求过于"]) {
        return @"操作过于频繁，请稍后再试";
    }
    return t;
}

'''
src = read(HUD_SRC)
if src is not None:
    if 'MiloFriendlyError' in src:
        print('错误文案转换已存在（跳过）')
    else:
        anchor = '-(void) switchHUDError:(NSString*)text {'
        if anchor in src:
            src = src.replace(anchor, MILO_FRIENDLY + anchor +
                              '\n    text = MiloFriendlyError(text);', 1)
            write(HUD_SRC, src)
            print('已在 switchHUDError: 注入中文错误文案转换')
        else:
            errors.append('UIView+WKCommon.m 未找到 switchHUDError:')

# ---------------------------------------------------------------- 8. 登录防连击
step('登录按钮防连击（3 秒节流，避免瞬间打满失败次数被锁）')
# 注意：本项目已用自定义登录视图重写登录流程（onContinue/onLogin 已不存在），
# 节流点取实际发请求的 -[WKLoginView loginBtnPressed]
LOGIN_VIEW = os.path.join(ROOT, 'Modules/WuKongLogin/WuKongLogin/Classes/Login/Src/WKLoginView.m')
src = read(LOGIN_VIEW)
if src is not None:
    if 'miloLoginThrottle' in src:
        print('登录节流已存在（跳过）')
    else:
        m = re.search(r'-\s*\(void\)\s*loginBtnPressed\s*\{', src)
        if m:
            src = src[:m.end()] + (
                '\n    static NSTimeInterval miloLoginThrottle = 0;'
                '\n    NSTimeInterval miloLoginNow = [[NSDate date] timeIntervalSince1970];'
                '\n    if (miloLoginNow - miloLoginThrottle < 3.0) { return; }'
                '\n    miloLoginThrottle = miloLoginNow;') + src[m.end():]
            write(LOGIN_VIEW, src)
            print('已注入 3 秒登录节流（WKLoginView.loginBtnPressed）')
        else:
            errors.append('WKLoginView.m 未找到 loginBtnPressed 方法')

# ---------------------------------------------------------------- 9. 切 HTTPS 域名
API_HOST = os.environ.get('MILO_API_HOST', '').strip()
step('服务端地址切换为 HTTPS 域名')
if not API_HOST:
    print('MILO_API_HOST 未设置，跳过（保持 http://IP:8090）')
else:
    src = read(APP_DELEGATE)
    if src is not None:
        if 'MILO_API_HOST' not in src and ('#define SERVER_IP @"101.35.120.27:8090"' in src
                                          or '#define SERVER_IP @"%s"' % API_HOST in src):
            src = src.replace('#define SERVER_IP @"101.35.120.27:8090"',
                              '#define SERVER_IP @"%s"' % API_HOST)
            if '#define HTTPS_ON false' in src:
                src = src.replace('#define HTTPS_ON false',
                                  '#define HTTPS_ON true // 合规：全程 HTTPS，API 走 Cloudflare')
            write(APP_DELEGATE, src)
            print('SERVER_IP -> %s，HTTPS_ON -> true' % API_HOST)
        elif '#define SERVER_IP @"%s"' % API_HOST in src:
            print('已是 %s（跳过）' % API_HOST)
        else:
            errors.append('AppDelegate.m 未找到 SERVER_IP 定义')

# ---------------------------------------------------------------- 10. 上传与媒体走直连
MEDIA_BASE = os.environ.get('MILO_MEDIA_BASE', '').strip()
step('上传/媒体走直连（绕开 Cloudflare 隧道的高延迟）')
if not MEDIA_BASE:
    print('MILO_MEDIA_BASE 未设置，跳过')
else:
    API_CLIENT = os.path.join(ROOT, 'Modules/WuKongBase/WuKongBase/Classes/Services/Base/WKAPIClient.m')
    src = read(API_CLIENT)
    if src is not None:
        old = 'NSString *base = [WKApp shared].config.fileBaseUrl;'
        n = src.count(old)
        if n:
            src = src.replace(old,
                              'NSString *base = @"%s"; // 媒体/上传走直连，避免隧道高延迟' % MEDIA_BASE)
            write(API_CLIENT, src)
            print('已替换 %d 处 fileBaseUrl -> %s' % (n, MEDIA_BASE))
        else:
            print('未找到 fileBaseUrl 用法（可能已替换）')

# ---------------------------------------------------------------- 11. 登录首点无效
step('修复登录需点两次（先提交输入法文本再读取密码）')
LOGIN_VIEW_M = os.path.join(ROOT, 'Modules/WuKongLogin/WuKongLogin/Classes/Login/Src/WKLoginView.m')
src = read(LOGIN_VIEW_M)
if src is not None:
    anchor = 'NSString *password = self.passwordTextField.text;'
    if '[self endEditing:YES];' in src:
        print('已修补（跳过）')
    elif anchor in src:
        src = src.replace(anchor,
                          '[self endEditing:YES]; // 提交输入法未落定文本，避免首点读到空密码\n    ' + anchor, 1)
        write(LOGIN_VIEW_M, src)
        print('已在读取密码前提交编辑状态')
    else:
        errors.append('WKLoginView.m 未找到密码读取语句')

# ---------------------------------------------------------------- 收尾
print('\n=== 结果 ===')
if errors:
    for e in errors:
        print('ERROR: %s' % e)
    sys.exit(1)
print('OK 版本 %s (%s)' % (MARKETING_VERSION, BUILD_NUMBER))
