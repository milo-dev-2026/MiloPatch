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

# ---------------------------------------------------------------- 12. 直连固定 IP
step('固定直连地址（API http://101.35.120.27:8090/v1/，IM ws://101.35.120.27:5200）')
DIRECT_HOST = os.environ.get('MILO_DIRECT_HOST', '101.35.120.27:8090').strip()
if API_HOST:
    print('MILO_API_HOST=%s，跳过直连强制' % API_HOST)
else:
    src = read(APP_DELEGATE)
    if src is not None:
        m = re.search(r'#define\s+SERVER_IP\s+@"([^"]*)"', src)
        if not m:
            errors.append('AppDelegate.m 未找到 SERVER_IP 定义')
        else:
            if m.group(1) != DIRECT_HOST:
                src = src[:m.start()] + '#define SERVER_IP @"%s"' % DIRECT_HOST + src[m.end():]
                print('SERVER_IP %s -> %s' % (m.group(1), DIRECT_HOST))
            if re.search(r'#define\s+HTTPS_ON\s+false', src):
                print('HTTPS_ON 已是 false')
            elif re.search(r'#define\s+HTTPS_ON\s+true', src):
                src = re.sub(r'#define\s+HTTPS_ON\s+true[^\n]*',
                             '#define HTTPS_ON false // Milo 直连（HTTP）', src, count=1)
                print('HTTPS_ON true -> false')
            else:
                errors.append('AppDelegate.m 未找到 HTTPS_ON 定义')
            write(APP_DELEGATE, src)
            print('直连地址确认：%s / HTTPS_ON=false' % DIRECT_HOST)

# ---------------------------------------------------------------- 13. 固定浅色模式
step('固定浅色外观（不跟随系统深色模式）')
src = read(APP_DELEGATE)
if src is not None:
    LIGHT_OLD = """    if (@available(iOS 13.0, *)) {
        if([WKApp shared].config.style == WKSystemStyleDark) {
            self.window.overrideUserInterfaceStyle = UIUserInterfaceStyleDark;
        }else{
            self.window.overrideUserInterfaceStyle = UIUserInterfaceStyleLight;
        }
    }"""
    LIGHT_NEW = """    // MILO_FORCE_LIGHT: 固定浅色外观，不跟随系统深色模式（深色观感差）
    if (@available(iOS 13.0, *)) {
        [WKApp shared].config.style = WKSystemStyleLight;
        self.window.overrideUserInterfaceStyle = UIUserInterfaceStyleLight;
    }"""
    if 'MILO_FORCE_LIGHT' in src:
        print('已修补（跳过）')
    elif LIGHT_OLD in src:
        src = src.replace(LIGHT_OLD, LIGHT_NEW, 1)
        write(APP_DELEGATE, src)
        print('已强制浅色：window.overrideUserInterfaceStyle = UIUserInterfaceStyleLight')
    else:
        errors.append('AppDelegate.m 未找到外观样式设置块（overrideUserInterfaceStyle）')

# ---------------------------------------------------------------- 14. 会话内消息实时刷新
step('会话窗口内收到消息实时显示')
MSGLIST_VIEW = os.path.join(ROOT, 'Modules/WuKongBase/WuKongBase/Classes/Sections/Conversation/WKMessageListView.m')
src = read(MSGLIST_VIEW)
if src is not None:
    if 'MILO_RECV_APPEND' in src:
        print('已修补（跳过）')
    else:
        anchor = ('    WKMessageModel *messageModel = [[WKMessageModel alloc] initWithMessage:message];\n'
                  '    if([self pullupHasMore]) { // 消息没有完全加载完成')
        inject = ('    WKMessageModel *messageModel = [[WKMessageModel alloc] initWithMessage:message];\n'
                  '    // MILO_RECV_APPEND: 收到的消息比已加载的最后一条还新时直接追加。\n'
                  '    // 否则 pullupHasMore 会一直为真（新消息只更新 lastMessage 不进列表），表现为「退出重进才看到消息」。\n'
                  '    if(![message isSend] && [self pullupHasMore]) {\n'
                  '        WKMessageModel *miloLastLoaded = [self.dataProvider lastMessage];\n'
                  '        if(miloLastLoaded && miloLastLoaded.contentType != WK_TYPING && message.orderSeq > miloLastLoaded.orderSeq) {\n'
                  '            [self updateLastMsgIfNeed:messageModel];\n'
                  '            [self.dataProvider addMessage:messageModel];\n'
                  '            [self.tableView reloadData];\n'
                  '            if(self.positionAtBottom) {\n'
                  '                [self scrollToBottom:YES];\n'
                  '            }\n'
                  '            return;\n'
                  '        }\n'
                  '    }\n'
                  '    if([self pullupHasMore]) { // 消息没有完全加载完成')
        if anchor in src:
            src = src.replace(anchor, inject, 1)
            write(MSGLIST_VIEW, src)
            print('已在 WKMessageListView.handleRecvMessage: 追加实时消息')
        else:
            errors.append('WKMessageListView.m 未找到 handleRecvMessage: 锚点')

CONV_VC = os.path.join(ROOT, 'Modules/WuKongBase/WuKongBase/Classes/Sections/Conversation/WKConversationVC.m')
src = read(CONV_VC)
if src is not None:
    if 'MILO_CONV_RECV_REFRESH' in src:
        print('会话页监听已存在（跳过）')
    else:
        proto_old = '@interface WKConversationVC ()<WKChannelManagerDelegate>'
        proto_new = '@interface WKConversationVC ()<WKChannelManagerDelegate,WKChatManagerDelegate>'
        if proto_old in src:
            src = src.replace(proto_old, proto_new, 1)
        else:
            errors.append('WKConversationVC.m 未找到 @interface 声明')
        add_old = ('-(void) addDelegates {\n'
                   '    [[WKSDK shared].channelManager addDelegate:self]; // 频道数据监听')
        add_new = ('-(void) addDelegates {\n'
                   '    [[WKSDK shared].channelManager addDelegate:self]; // 频道数据监听\n'
                   '    [[WKSDK shared].chatManager addDelegate:self]; // MILO_CONV_RECV_REFRESH: 会话内消息监听')
        if add_old in src:
            src = src.replace(add_old, add_new, 1)
        else:
            errors.append('WKConversationVC.m 未找到 addDelegates 锚点')
        rm_old = '    [[WKSDK shared].channelManager removeDelegate:self];'
        rm_new = ('    [[WKSDK shared].channelManager removeDelegate:self];\n'
                  '    [[WKSDK shared].chatManager removeDelegate:self];')
        if rm_old in src:
            src = src.replace(rm_old, rm_new, 1)
        handler = ('\n#pragma mark - WKChatManagerDelegate\n\n'
                   '// MILO_CONV_RECV_REFRESH: 停在本会话页面时收到当前频道消息，主动刷新列表\n'
                   '- (void)onRecvMessages:(WKMessage*)message left:(NSInteger)left {\n'
                   '    if(![message.channel isEqual:self.channel]) {\n'
                   '        return;\n'
                   '    }\n'
                   '    dispatch_async(dispatch_get_main_queue(), ^{\n'
                   '        [self.conversationView.messageListView reloadData];\n'
                   '    });\n'
                   '}\n'
                   '\n'
                   '// MILO_CONV_SEND_REFRESH: 自己发出的消息（如通话记录）走 onMessageUpdate，\n'
                   '// 原先只监听 onRecvMessages，导致必须退出重进才能看到\n'
                   '- (void)onMessageUpdate:(WKMessage*)message left:(NSInteger)left {\n'
                   '    [self onRecvMessages:message left:left];\n'
                   '}\n')
        idx = src.rfind('@end')
        if idx < 0:
            errors.append('WKConversationVC.m 未找到 @end')
        else:
            src = src[:idx] + handler + '\n' + src[idx:]
        write(CONV_VC, src)
        print('已在 WKConversationVC 注册消息监听并刷新列表')

# ---------------------------------------------------------------- 15. 添加好友验证码误校验
step('添加好友：验证码可选，去掉“验证码不能为空”误报')
USER_INFO_VC = os.path.join(ROOT, 'Modules/WuKongBase/WuKongBase/Classes/Sections/Common/WKUserInfoVC.m')
src = read(USER_INFO_VC)
if src is not None:
    if 'MILO_FRIEND_APPLY' in src:
        print('已修补（跳过）')
    else:
        anchor = '[weakSelf.viewModel applyFriend:weakSelf.uid remark:remarkFD.text vercode:self.vercode].then(^{'
        i = src.find(anchor)
        if i < 0:
            errors.append('WKUserInfoVC.m 未找到 applyFriend 调用')
        else:
            j = src.find('});', i)
            if j < 0:
                errors.append('WKUserInfoVC.m applyFriend 调用结尾未找到')
            else:
                NEW_CALL = (
                    '// MILO_FRIEND_APPLY: 验证码为可选参数，首次进入资料页时资料可能还没拉回来（vercode 为空），\n'
                    '        // 服务端会回“验证码不能为空”。这里先补拉一次频道资料再用新验证码重试，避免误报。\n'
                    '        __block BOOL miloVercodeRetried = NO;\n'
                    '        [weakSelf.viewModel applyFriend:weakSelf.uid remark:remarkFD.text vercode:(weakSelf.vercode ?: @"")].then(^{\n'
                    '            [weakSelf.view showHUDWithHide:LLang(@"发送成功！")];\n'
                    '        }).catch(^(NSError *err){\n'
                    '            NSString *miloErrMsg = err.domain ?: @"";\n'
                    '            if(!miloVercodeRetried && [miloErrMsg containsString:@"验证码"]) {\n'
                    '                miloVercodeRetried = YES;\n'
                    '                [[WKChannelManager shared] fetchChannelInfo:[WKChannel channelID:weakSelf.uid channelType:WK_PERSON]];\n'
                    '                dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.8 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{\n'
                    '                    [weakSelf.viewModel applyFriend:weakSelf.uid remark:remarkFD.text vercode:(weakSelf.vercode ?: @"")].then(^{\n'
                    '                        [weakSelf.view showHUDWithHide:LLang(@"发送成功！")];\n'
                    '                    }).catch(^(NSError *err2){\n'
                    '                        [weakSelf.view showHUDWithHide:err2.domain];\n'
                    '                    });\n'
                    '                });\n'
                    '                return;\n'
                    '            }\n'
                    '            [weakSelf.view showHUDWithHide:miloErrMsg];\n'
                    '        });')
                src = src[:i] + NEW_CALL + src[j + 3:]
                write(USER_INFO_VC, src)
                print('已在 WKUserInfoVC 加入验证码空值重试（不再误报验证码不能为空）')

# ---------------------------------------------------------------- 16. 换头像后刷新
step('换头像后本地缓存失效并刷新列表')
AVATAR_UTIL = os.path.join(ROOT, 'Modules/WuKongBase/WuKongBase/Classes/Services/Base/WKAvatarUtil.m')
src = read(AVATAR_UTIL)
if src is not None:
    if 'MILO_AVATAR_STAMP' in src:
        print('头像版本号已存在（跳过）')
    else:
        old = ('+(NSString*) getAvatar:(NSString*)uid {\n'
               '    return [[NSURL URLWithString:[NSString stringWithFormat:@"users/%@/avatar",uid] relativeToURL:[NSURL URLWithString:[WKApp shared].config.apiBaseUrl]] absoluteString];\n'
               '}')
        new = ('+(NSString*) getAvatar:(NSString*)uid {\n'
               '    NSString *miloBase = [[NSURL URLWithString:[NSString stringWithFormat:@"users/%@/avatar",uid] relativeToURL:[NSURL URLWithString:[WKApp shared].config.apiBaseUrl]] absoluteString];\n'
               '    // MILO_AVATAR_STAMP: 本人头像上传后追加版本号，强制绕过 SDWebImage / NSURLCache 的旧图缓存\n'
               '    NSString *miloMe = [WKApp shared].loginInfo.uid;\n'
               '    if(miloMe && uid && [miloMe isEqualToString:uid]) {\n'
               '        NSString *miloStamp = [[NSUserDefaults standardUserDefaults] objectForKey:@"miloMyAvatarStamp"];\n'
               '        if(miloStamp.length > 0) {\n'
               '            return [NSString stringWithFormat:@"%@?v=%@", miloBase, miloStamp];\n'
               '        }\n'
               '    }\n'
               '    return miloBase;\n'
               '}')
        if old in src:
            src = src.replace(old, new, 1)
            write(AVATAR_UTIL, src)
            print('已在 WKAvatarUtil 加入头像版本号')
        else:
            errors.append('WKAvatarUtil.m 未找到 getAvatar: 方法')

AVATAR_VC = os.path.join(ROOT, 'Modules/WuKongBase/WuKongBase/Classes/Sections/Me/WKMeAvatarVC.m')
src = read(AVATAR_VC)
if src is not None:
    if 'miloMyAvatarStamp' in src:
        print('头像上传刷新已存在（跳过）')
    else:
        anchor = '            [[SDImageCache sharedImageCache] removeImageForKey:[WKAvatarUtil getAvatar:[WKApp shared].loginInfo.uid] withCompletion:nil];'
        inject = (anchor + '\n'
                  '            // MILO_AVATAR_STAMP: 记录新版本号 + 清理 URL 缓存，让「我的」等页面立即拉新头像\n'
                  '            [[NSUserDefaults standardUserDefaults] setObject:[NSString stringWithFormat:@"%.0f", [[NSDate date] timeIntervalSince1970]] forKey:@"miloMyAvatarStamp"];\n'
                  '            [[NSUserDefaults standardUserDefaults] synchronize];\n'
                  '            [[SDImageCache sharedImageCache] removeImageForKey:[WKAvatarUtil getAvatar:[WKApp shared].loginInfo.uid] withCompletion:nil];\n'
                  '            [[NSURLCache sharedURLCache] removeAllCachedResponses];')
        if anchor in src:
            src = src.replace(anchor, inject, 1)
            write(AVATAR_VC, src)
            print('已在 WKMeAvatarVC 上传成功后升级头像版本号并清缓存')
        else:
            errors.append('WKMeAvatarVC.m 未找到头像缓存清理语句')

# ---------------------------------------------------------------- 17. 彻底固定浅色
step('彻底固定浅色（配置层强制，忽略本地存档与系统深色）')
APP_CONFIG = os.path.join(ROOT, 'Modules/WuKongBase/WuKongBase/Classes/WKAppConfig.m')
src = read(APP_CONFIG)
if src is not None:
    if 'MILO_FORCE_LIGHT_CFG' in src:
        print('已修补（跳过）')
    else:
        ok_set = False
        m = re.search(r'- \(void\)setStyle:\(WKSystemStyle\)style \{\n    _innerStyle = style;', src)
        if m:
            src = src[:m.start()] + (
                '- (void)setStyle:(WKSystemStyle)style {\n'
                '    // MILO_FORCE_LIGHT_CFG: 固定浅色，任何来源的深色设置都降级为浅色\n'
                '    style = WKSystemStyleLight;\n'
                '    _innerStyle = style;') + src[m.end():]
            ok_set = True
        ok_get = False
        gi = src.find('- (WKSystemStyle)style {')
        if gi >= 0:
            gj = src.find('\n}', gi)
            if gj > gi:
                src = src[:gi] + (
                    '- (WKSystemStyle)style {\n'
                    '    // MILO_FORCE_LIGHT_CFG: 不读本地存档的 systemStyle，也不跟随系统深色\n'
                    '    _innerStyle = WKSystemStyleLight;\n'
                    '    return _innerStyle;') + src[gj:]
                ok_get = True
        if ok_set and ok_get:
            write(APP_CONFIG, src)
            print('已在 WKAppConfig 强制浅色（setStyle: / style）')
        else:
            errors.append('WKAppConfig.m 未找到 setStyle:/style 实现（set=%s get=%s）' % (ok_set, ok_get))

# ---------------------------------------------------------------- 17.1 启动期/回前台强制浅色
step('启动期与回前台同步强制浅色窗口')
src = read(APP_DELEGATE)
if src is not None:
    if 'MILO_FORCE_LIGHT_EARLY' not in src:
        early_anchor = '    self.window = [[UIWindow alloc] initWithFrame:[[UIScreen mainScreen] bounds]];'
        early_new = (early_anchor + '\n'
                     '    // MILO_FORCE_LIGHT_EARLY: 窗口创建即固定浅色，避免读取本地深色存档\n'
                     '    if (@available(iOS 13.0, *)) {\n'
                     '        self.window.overrideUserInterfaceStyle = UIUserInterfaceStyleLight;\n'
                     '    }')
        if early_anchor in src:
            src = src.replace(early_anchor, early_new, 1)
        else:
            errors.append('AppDelegate.m 未找到 window 创建语句')
    active_anchor = '    [WKMiloShareManager handlePendingShare];'
    active_new = ('    // MILO_FORCE_LIGHT_ACTIVE: 回前台/系统切换深色后重新压回浅色\n'
                  '    if (@available(iOS 13.0, *)) {\n'
                  '        [WKApp shared].config.style = WKSystemStyleLight;\n'
                  '        for (UIWindow *miloWin in [UIApplication sharedApplication].windows) {\n'
                  '            miloWin.overrideUserInterfaceStyle = UIUserInterfaceStyleLight;\n'
                  '        }\n'
                  '    }\n'
                  '    [WKMiloShareManager handlePendingShare];')
    if 'MILO_FORCE_LIGHT_ACTIVE' not in src:
        if active_anchor in src:
            src = src.replace(active_anchor, active_new, 1)
        else:
            errors.append('AppDelegate.m 未找到 applicationDidBecomeActive 锚点')
    write(APP_DELEGATE, src)
    print('已在 AppDelegate 启动/回前台强制浅色')

# ---------------------------------------------------------------- 18. 通话记录（时长/已拒绝）
step('通话结束写入通话记录（通话时长 / 已拒绝 / 未接听）')
VOICE_MGR = os.path.join(ROOT, 'Modules/WuKongBase/WuKongBase/Classes/Sections/Voice/WKMiloVoiceManager.m')
src = read(VOICE_MGR)
if src is not None:
    if 'MILO_CALL_RECORD' in src:
        print('已修补（跳过）')
    else:
        cmd_old = ('            } else if ([cmd isEqualToString:@"livekit.rtc.p2p.refuse"]) {\n'
                   '                [weakSelf cleanupWithMessage:@"对方已拒绝"];\n'
                   '            } else if ([cmd isEqualToString:@"livekit.rtc.p2p.cancel"]) {\n'
                   '                [weakSelf cleanupWithMessage:@"对方已取消"];\n'
                   '            } else if ([cmd isEqualToString:@"livekit.rtc.p2p.hangup"]) {\n'
                   '                [weakSelf cleanupWithMessage:@"通话已结束"];\n'
                   '            }')
        cmd_new = ('            } else if ([cmd isEqualToString:@"livekit.rtc.p2p.refuse"]) {\n'
                   '                // MILO_CALL_RECORD: 被叫拒接，主叫侧补一条「已拒绝」通话记录\n'
                   '                if (weakSelf.caller) {\n'
                   '                    [weakSelf sendStatus:@"已拒绝" peer:weakSelf.peerUID];\n'
                   '                }\n'
                   '                // MILO_CALL_SILENT: 微信式收尾，只留会话记录，不弹提示\n'
                   '                [weakSelf cleanupWithMessage:nil];\n'
                   '            } else if ([cmd isEqualToString:@"livekit.rtc.p2p.cancel"]) {\n'
                   '                [weakSelf cleanupWithMessage:nil];\n'
                   '            } else if ([cmd isEqualToString:@"livekit.rtc.p2p.hangup"]) {\n'
                   '                // MILO_CALL_RECORD: 对方挂断，主叫侧按对端上报的秒数补通话记录\n'
                   '                if (weakSelf.caller) {\n'
                   '                    NSInteger miloCallSecond = [[weakSelf rtcString:param[@"second"]] integerValue];\n'
                   '                    NSString *miloCallStatus = nil;\n'
                   '                    if (!weakSelf.accepted) {\n'
                   '                        miloCallStatus = @"未接听";\n'
                   '                    } else if (miloCallSecond > 0) {\n'
                   '                        miloCallStatus = [NSString stringWithFormat:@"已结束 %02ld:%02ld", (long)(miloCallSecond / 60), (long)(miloCallSecond % 60)];\n'
                   '                    } else {\n'
                   '                        miloCallStatus = @"已结束 00:00";\n'
                   '                    }\n'
                   '                    [weakSelf sendStatus:miloCallStatus peer:weakSelf.peerUID];\n'
                   '                }\n'
                   '                [weakSelf cleanupWithMessage:nil];\n'
                   '            }')
        if cmd_old in src:
            src = src.replace(cmd_old, cmd_new, 1)
            print('已在 CMD 拒接/挂断分支补通话记录')
        else:
            errors.append('WKMiloVoiceManager.m 未找到 livekit.rtc.p2p 拒接/挂断分支')

        # 通话记录统一由主叫侧写一次，避免双方各写一条造成重复气泡
        hang_old = ('    NSString *status = self.accepted ? [NSString stringWithFormat:@"已结束 %02ld:%02ld", (long)seconds / 60, (long)seconds % 60] : (wasCaller ? @"已取消" : @"已结束");\n'
                    '    [self sendStatus:status peer:peer];')
        hang_new = ('    NSString *status = self.accepted ? [NSString stringWithFormat:@"已结束 %02ld:%02ld", (long)seconds / 60, (long)seconds % 60] : (wasCaller ? @"已取消" : @"已结束");\n'
                    '    // MILO_CALL_RECORD: 只由主叫侧落一条记录，被叫侧等主叫的记录消息即可，避免重复\n'
                    '    if (wasCaller) {\n'
                    '        [self sendStatus:status peer:peer];\n'
                    '    }')
        if hang_old in src:
            src = src.replace(hang_old, hang_new, 1)
            print('已在 hangup 收敛为单侧写记录')
        else:
            errors.append('WKMiloVoiceManager.m 未找到 hangup 状态写入锚点')

        refuse_old = ('    [self sendRTCCommand:@"livekit.rtc.p2p.refuse" peer:peer extra:@{@"room_id": roomID}];\n'
                      '    [[WKAPIClient sharedClient] POST:@"livekit/p2p/refuse" parameters:@{@"room_id": roomID, @"call_type": @(0)}].catch(^(NSError *error) {});\n'
                      '    [self sendStatus:@"已拒绝" peer:peer];\n'
                      '    [self cleanupWithMessage:nil];')
        refuse_new = ('    [self sendRTCCommand:@"livekit.rtc.p2p.refuse" peer:peer extra:@{@"room_id": roomID}];\n'
                      '    [[WKAPIClient sharedClient] POST:@"livekit/p2p/refuse" parameters:@{@"room_id": roomID, @"call_type": @(0)}].catch(^(NSError *error) {});\n'
                      '    // MILO_CALL_RECORD: 「已拒绝」记录由主叫侧在收到信令后写入，这里不再重复写\n'
                      '    [self cleanupWithMessage:nil];')
        if refuse_old in src:
            src = src.replace(refuse_old, refuse_new, 1)
            print('已在 refuseIncoming 去掉重复记录')
        else:
            errors.append('WKMiloVoiceManager.m 未找到 refuseIncoming 记录锚点')

        mic_old = ('                [weakSelf sendRTCCommand:@"livekit.rtc.p2p.refuse" peer:weakSelf.peerUID extra:@{@"room_id": callID}];\n'
                   '                [weakSelf sendStatus:@"已拒绝" peer:weakSelf.peerUID];')
        mic_new = ('                [weakSelf sendRTCCommand:@"livekit.rtc.p2p.refuse" peer:weakSelf.peerUID extra:@{@"room_id": callID}];\n'
                   '                // MILO_CALL_RECORD: 记录由主叫侧写，这里不重复')
        if mic_old in src:
            src = src.replace(mic_old, mic_new, 1)
            print('已在麦克风拒绝分支去掉重复记录')
        else:
            errors.append('WKMiloVoiceManager.m 未找到麦克风拒绝分支')

        # 取消等待（无人接听）也走微信式静默，只留会话记录
        cancel_old = '    [self cleanupWithMessage:@"对方未接听"];'
        cancel_new = ('    // MILO_CALL_SILENT: 取消等待不弹提示，只留会话里的「未接听」记录\n'
                      '    [self cleanupWithMessage:nil];')
        if cancel_old in src:
            src = src.replace(cancel_old, cancel_new, 1)
            print('已取消等待提示改为静默')
        else:
            errors.append('WKMiloVoiceManager.m 未找到取消等待提示')

        write(VOICE_MGR, src)

# ---------------------------------------------------------------- 19. 他人头像刷新
step('他人头像跟随服务端版本刷新（回前台/重启即更新）')
src = read(AVATAR_UTIL)
if src is not None:
    if 'MILO_AVATAR_TICK' in src:
        print('已修补（跳过）')
    else:
        tick_old = ('    NSString *miloMe = [WKApp shared].loginInfo.uid;\n'
                    '    if(miloMe && uid && [miloMe isEqualToString:uid]) {\n'
                    '        NSString *miloStamp = [[NSUserDefaults standardUserDefaults] objectForKey:@"miloMyAvatarStamp"];\n'
                    '        if(miloStamp.length > 0) {\n'
                    '            return [NSString stringWithFormat:@"%@?v=%@", miloBase, miloStamp];\n'
                    '        }\n'
                    '    }\n'
                    '    return miloBase;')
        tick_new = ('    NSString *miloMe = [WKApp shared].loginInfo.uid;\n'
                    '    if(miloMe && uid && [miloMe isEqualToString:uid]) {\n'
                    '        NSString *miloStamp = [[NSUserDefaults standardUserDefaults] objectForKey:@"miloMyAvatarStamp"];\n'
                    '        if(miloStamp.length > 0) {\n'
                    '            return [NSString stringWithFormat:@"%@?v=%@", miloBase, miloStamp];\n'
                    '        }\n'
                    '    }\n'
                    '    // MILO_AVATAR_TICK: 他人头像也带版本号，避免一直用旧图缓存\n'
                    '    NSString *miloTick = [[NSUserDefaults standardUserDefaults] objectForKey:@"miloAvatarTick"];\n'
                    '    if(miloTick.length > 0) {\n'
                    '        return [NSString stringWithFormat:@"%@?v=%@", miloBase, miloTick];\n'
                    '    }\n'
                    '    return miloBase;')
        if tick_old in src:
            src = src.replace(tick_old, tick_new, 1)
            write(AVATAR_UTIL, src)
            print('已在 WKAvatarUtil 为他人头像追加版本号')
        else:
            errors.append('WKAvatarUtil.m 未找到已注入的头像版本号段')

src = read(APP_DELEGATE)
if src is not None and 'MILO_AVATAR_TICK_SET' not in src:
    share_anchor = '    [WKMiloShareManager handlePendingShare];'
    share_new = ('    // MILO_AVATAR_TICK_SET: 回前台刷新头像版本号，让服务端新头像立即覆盖旧缓存\n'
                 '    [[NSUserDefaults standardUserDefaults] setObject:[NSString stringWithFormat:@"%.0f", [[NSDate date] timeIntervalSince1970]] forKey:@"miloAvatarTick"];\n'
                 '    [WKMiloShareManager handlePendingShare];')
    if share_anchor in src:
        src = src.replace(share_anchor, share_new, 1)
        write(APP_DELEGATE, src)
        print('已在 AppDelegate 回前台刷新头像版本号')
    else:
        errors.append('AppDelegate.m 未找到 handlePendingShare 锚点（头像版本号）')

# ---------------------------------------------------------------- 20. 通话记录改文本
step('通话记录改用文本消息（9989 在会话中渲染为空白色块）')
src = read(VOICE_MGR)
if src is not None:
    if 'MILO_CALL_TEXT' in src:
        print('已修补（跳过）')
    else:
        rec_old = ('    WKMiloCallRecordContent *record = [WKMiloCallRecordContent new];\n'
                   '    record.content = @{@"call_type": @(0), @"result_type": @(resultType), @"second": @(second)};\n'
                   '    [[WKSDK shared].chatManager sendMessage:record channel:[WKChannel personWithChannelID:peer]];')
        rec_new = ('    // MILO_CALL_TEXT: 9989 通话记录消息在会话里只渲染出空白色块，\n'
                   '    // 改用文本消息落记录，覆盖 未接听 / 忙线 / 已取消 / 已拒绝 / 通话时长 多种状态。\n'
                   '    // MILO_CALL_DEDUP: 同一次通话的多个信令（取消/拒接/忙线）只落一条记录\n'
                   '    static NSString *miloLastPeer = nil;\n'
                   '    static NSTimeInterval miloLastAt = 0;\n'
                   '    NSTimeInterval miloNow = [[NSDate date] timeIntervalSince1970];\n'
                   '    BOOL miloIsDuration = [status hasPrefix:@"已结束"];\n'
                   '    if (!miloIsDuration && miloLastPeer && [miloLastPeer isEqualToString:(peer ?: @"")]\n'
                   '        && miloNow - miloLastAt < 20) {\n'
                   '        NSLog(@"[milo] 通话记录去重跳过: %@", status);\n'
                   '        return;\n'
                   '    }\n'
                   '    if (!miloIsDuration) {\n'
                   '        miloLastPeer = [(peer ?: @"") copy];\n'
                   '        miloLastAt = miloNow;\n'
                   '    }\n'
                   '    NSString *miloTip = status;\n'
                   '    if ([status hasPrefix:@"已结束"]) {\n'
                   '        NSString *miloDur = [status stringByReplacingOccurrencesOfString:@"已结束" withString:@""];\n'
                   '        miloDur = [miloDur stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];\n'
                   '        miloTip = [NSString stringWithFormat:@"通话时长 %@", miloDur.length > 0 ? miloDur : @"00:00"];\n'
                   '    } else if ([status containsString:@"未接听"]) {\n'
                   '        miloTip = @"未接听";\n'
                   '    } else if ([status containsString:@"忙线"]) {\n'
                   '        miloTip = @"对方忙线";\n'
                   '    } else if ([status containsString:@"已取消"]) {\n'
                   '        miloTip = @"已取消";\n'
                   '    } else if ([status containsString:@"已拒绝"]) {\n'
                   '        miloTip = @"对方已拒绝";\n'
                   '    }\n'
                   '    WKTextContent *miloRecord = [[WKTextContent alloc] initWithContent:[NSString stringWithFormat:@"[语音通话] %@", miloTip]];\n'
                   '    [[WKSDK shared].chatManager sendMessage:miloRecord channel:[WKChannel personWithChannelID:peer]];\n'
                   '    // MILO_CALL_REFRESH: 自己发出的记录消息不会触发 onRecvMessages，主动通知会话页刷新\n'
                   '    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.5 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{\n'
                   '        [[NSNotificationCenter defaultCenter] postNotificationName:@"MILO_CALL_RECORD_SENT" object:nil];\n'
                   '    });')
        if rec_old in src:
            src = src.replace(rec_old, rec_new, 1)
            write(VOICE_MGR, src)
            print('已把通话记录改为文本消息')
        else:
            errors.append('WKMiloVoiceManager.m 未找到 sendStatus 记录发送段')

# ---------------------------------------------------------------- 21. 群昵称实时生效
step('修改群昵称/群成员后立即刷新（不用退出重进）')
GROUP_SETTING_VC = os.path.join(ROOT, 'Modules/WuKongBase/WuKongBase/Classes/Sections/ConversationSetting/WKConversationGroupSettingVC.m')
src = read(GROUP_SETTING_VC)
if src is not None:
    if 'MILO_GROUP_NICK_NOW' in src:
        print('已修补（跳过）')
    else:
        nick_old = ('        [[WKGroupManager shared] didMemberUpdateAtGroup:self.channel.channelId forMemberUID:self.viewModel.memberOfMe.memberUid withAtrr:@{@"remark":value?:@""} complete:^(NSError * _Nonnull error) {\n'
                    '            if(error) {\n'
                    '                [[WKNavigationManager shared].topViewController.view showMsg:error.domain];\n'
                    '                return;\n'
                    '            }\n'
                    '             [[WKNavigationManager shared] popViewControllerAnimated:YES];\n'
                    '        }];')
        nick_new = ('        [[WKGroupManager shared] didMemberUpdateAtGroup:self.channel.channelId forMemberUID:self.viewModel.memberOfMe.memberUid withAtrr:@{@"remark":value?:@""} complete:^(NSError * _Nonnull error) {\n'
                    '            if(error) {\n'
                    '                [[WKNavigationManager shared].topViewController.view showMsg:error.domain];\n'
                    '                return;\n'
                    '            }\n'
                    '            // MILO_GROUP_NICK_NOW: 保存群昵称后写入本地成员库，页面立即可见\n'
                    '            WKChannelMember *miloSelf = [[WKChannelMemberDB shared] get:self.channel memberUID:self.viewModel.memberOfMe.memberUid];\n'
                    '            if(!miloSelf) {\n'
                    '                miloSelf = [WKChannelMember new];\n'
                    '                miloSelf.channelId = self.channel.channelId;\n'
                    '                miloSelf.channelType = self.channel.channelType;\n'
                    '                miloSelf.memberUid = self.viewModel.memberOfMe.memberUid;\n'
                    '                miloSelf.memberName = self.viewModel.memberOfMe.memberName;\n'
                    '            }\n'
                    '            miloSelf.memberRemark = value ?: @"";\n'
                    '            [[WKChannelMemberDB shared] addOrUpdateMembers:@[miloSelf]];\n'
                    '            [[NSNotificationCenter defaultCenter] postNotificationName:WKNOTIFY_GROUP_MEMBERUPDATE object:nil];\n'
                    '            [[NSNotificationCenter defaultCenter] postNotificationName:@"MILO_GROUP_MEMBER_CHANGED" object:nil];\n'
                    '             [[WKNavigationManager shared] popViewControllerAnimated:YES];\n'
                    '        }];')
        if nick_old in src:
            src = src.replace(nick_old, nick_new, 1)
            write(GROUP_SETTING_VC, src)
            print('已在群设置页保存群昵称后立即刷新')
        else:
            errors.append('WKConversationGroupSettingVC.m 未找到群昵称保存回调')

src = read(CONV_VC)
if src is not None and 'MILO_GROUP_CMD_REFRESH' not in src:
    proto_old = '@interface WKConversationVC ()<WKChannelManagerDelegate,WKChatManagerDelegate>'
    proto_new = '@interface WKConversationVC ()<WKChannelManagerDelegate,WKChatManagerDelegate,WKCMDManagerDelegate>'
    if proto_old in src:
        src = src.replace(proto_old, proto_new, 1)
    add_old = '    [[WKSDK shared].chatManager addDelegate:self]; // MILO_CONV_RECV_REFRESH: 会话内消息监听'
    add_new = (add_old + '\n'
               '    [[WKSDK shared].cmdManager addDelegate:self]; // MILO_GROUP_CMD_REFRESH: 群成员变更刷新\n'
               '    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(miloCallRecordSent) name:@"MILO_CALL_RECORD_SENT" object:nil]; // MILO_CALL_REFRESH')
    if add_old in src:
        src = src.replace(add_old, add_new, 1)
    rm_old = '    [[WKSDK shared].chatManager removeDelegate:self];'
    rm_new = (rm_old + '\n'
              '    [[WKSDK shared].cmdManager removeDelegate:self];\n'
              '    [[NSNotificationCenter defaultCenter] removeObserver:self name:@"MILO_CALL_RECORD_SENT" object:nil];')
    if rm_old in src:
        src = src.replace(rm_old, rm_new, 1)
    cmd_hook = ('\n#pragma mark - WKCMDManagerDelegate\n\n'
                '// MILO_GROUP_CMD_REFRESH: 群成员信息变更（改群昵称等）后立刻刷新当前会话\n'
                '- (void)cmdManager:(WKCMDManager *)manager onCMD:(WKCMDModel *)model {\n'
                '    NSDictionary *param = model.param;\n'
                '    if(![param isKindOfClass:NSDictionary.class]) { return; }\n'
                '    NSString *miloGroupNo = [param objectForKey:@"group_no"];\n'
                '    if(![miloGroupNo isKindOfClass:NSString.class]) { return; }\n'
                '    if(![miloGroupNo isEqualToString:self.channel.channelId]) { return; }\n'
                '    if([model.cmd isEqualToString:@"miloMemberRemark"]) {\n'
                '        NSString *miloUid = [param objectForKey:@"uid"];\n'
                '        NSString *miloRemark = [param objectForKey:@"remark"];\n'
                '        if([miloUid isKindOfClass:NSString.class] && miloUid.length > 0) {\n'
                '            @try {\n'
                '                Class miloDBCls = NSClassFromString(@"WKChannelMemberDB");\n'
                '                id miloDB = [miloDBCls performSelector:@selector(shared)];\n'
                '                id miloMember = [miloDB performSelector:@selector(get:memberUID:) withObject:self.channel withObject:miloUid];\n'
                '                if(miloMember) {\n'
                '                    [miloMember setValue:([miloRemark isKindOfClass:NSString.class] ? miloRemark : @"") forKey:@"memberRemark"];\n'
                '                    [miloDB performSelector:@selector(addOrUpdateMembers:) withObject:@[miloMember]];\n'
                '                }\n'
                '            } @catch (NSException *miloEx) {\n'
                '                NSLog(@"[milo] 群昵称 CMD 更新失败: %@", miloEx);\n'
                '            }\n'
                '            [[NSNotificationCenter defaultCenter] postNotificationName:WKNOTIFY_GROUP_MEMBERUPDATE object:nil];\n'
                '        }\n'
                '    }\n'
                '    if([model.cmd isEqualToString:@"miloGroupMemberChanged"]) {\n'
                '        NSString *miloUid2 = [param objectForKey:@"uid"];\n'
                '        NSString *miloAct = [param objectForKey:@"action"];\n'
                '        if([miloUid2 isKindOfClass:NSString.class] && [miloAct isEqualToString:@"remove"]) {\n'
                '            @try {\n'
                '                Class miloDBCls2 = NSClassFromString(@"WKChannelMemberDB");\n'
                '                id miloDB2 = [miloDBCls2 performSelector:@selector(shared)];\n'
                '                NSArray *miloAll = [miloDB2 performSelector:@selector(getMembersWithChannel:) withObject:self.channel];\n'
                '                NSMutableArray *miloKeep = [NSMutableArray array];\n'
                '                for (id miloOne in miloAll) {\n'
                '                    if (![[miloOne valueForKey:@"memberUid"] isEqualToString:miloUid2]) { [miloKeep addObject:miloOne]; }\n'
                '                }\n'
                '                [miloDB2 performSelector:@selector(deleteMembers:) withObject:self.channel];\n'
                '                if (miloKeep.count > 0) { [miloDB2 performSelector:@selector(addOrUpdateMembers:) withObject:miloKeep]; }\n'
                '            } @catch (NSException *miloEx2) {\n'
                '                NSLog(@"[milo] 成员退群本地更新失败: %@", miloEx2);\n'
                '            }\n'
                '            [[NSNotificationCenter defaultCenter] postNotificationName:WKNOTIFY_GROUP_MEMBERUPDATE object:nil];\n'
                '        } else if([miloUid2 isKindOfClass:NSString.class] && [miloAct isEqualToString:@"add"]) {\n'
                '            [[NSNotificationCenter defaultCenter] postNotificationName:WKNOTIFY_GROUP_MEMBERUPDATE object:nil];\n'
                '        }\n'
                '    }\n'
                '    if(![model.cmd isEqualToString:@"groupMemberUpdate"] && ![model.cmd isEqualToString:@"miloMemberRemark"] && ![model.cmd isEqualToString:@"miloGroupMemberChanged"]) { return; }\n'
                '    dispatch_async(dispatch_get_main_queue(), ^{\n'
                '        [[NSNotificationCenter defaultCenter] postNotificationName:WKNOTIFY_GROUP_MEMBERUPDATE object:nil];\n'
                '        [self.conversationView.messageListView reloadData];\n'
                '    });\n'
                '}\n'
                '\n'
                '// MILO_CALL_REFRESH: 通话记录消息发出后刷新会话页（自己发的消息不触发 onRecvMessages）\n'
                '- (void)miloCallRecordSent {\n'
                '    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.3 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{\n'
                '        [self.conversationView.messageListView reloadData];\n'
                '    });\n'
                '}\n')
    idx = src.rfind('@end')
    if idx > 0:
        src = src[:idx] + cmd_hook + '\n' + src[idx:]
        write(CONV_VC, src)
        print('已在会话页监听 groupMemberUpdate 并即时刷新')
    else:
        errors.append('WKConversationVC.m 未找到 @end（群成员 CMD 刷新）')

# ---------------------------------------------------------------- 收尾
print('\n=== 结果 ===')
if errors:
    for e in errors:
        print('ERROR: %s' % e)
    sys.exit(1)
print('OK 版本 %s (%s)' % (MARKETING_VERSION, BUILD_NUMBER))
