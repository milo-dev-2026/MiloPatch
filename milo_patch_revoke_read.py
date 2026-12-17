#!/usr/bin/env python3
# Milo: restore message revoke long-press menu + revoke remind default on + sync read receipt extras in person chat
import sys

APP = "Modules/WuKongBase/WuKongBase/Classes/WKApp.m"
SETTING = "Modules/WuKongBase/WuKongBase/Classes/Sections/Common/WKChannelSettingManager.m"
SYSMSG = "Modules/WuKongBase/WuKongBase/Classes/Sections/Common/WKSystemMessageHandler.m"

# ---------- 1. 消息长按菜单：恢复「撤回」 ----------
FORWARD_ANCHOR = """    // 转发
    [[WKApp shared] addMessageAllowForward:WK_TEXT];"""

REVOKE_MENU = """    // 撤回
    [self setMethod:WKPOINT_LONGMENUS_REVOKE handler:^id _Nullable(id  _Nonnull param) {
        WKMessageModel *message = param[@"message"];
        
        if(message.status != WK_MESSAGE_SUCCESS) {
            return nil;
        }
        if(message.messageId == 0) { // 本地消息
            return nil;
        }
        if(message.remoteExtra.revoke) { // 已经撤回过的消息不再显示
            return nil;
        }
        
        BOOL isManager = false;
        if(message.channel.channelType == WK_GROUP) {
            isManager = [[WKSDK shared].channelManager isManager:message.channel memberUID:[WKApp shared].loginInfo.uid];
        }
        if(!isManager) {
            if(![message isSend]) {
                return nil;
            }
            NSInteger revokeSecond = 2*60;
            if(WKApp.shared.remoteConfig.revokeSecond == -1) {
                revokeSecond = -1;
            } else if(WKApp.shared.remoteConfig.revokeSecond>0) {
                revokeSecond = WKApp.shared.remoteConfig.revokeSecond;
            }
            
            if(revokeSecond>0) {
                if( [[NSDate date] timeIntervalSince1970] - message.timestamp > revokeSecond) { // 超过时限则不显示撤回
                    return nil;
                }
            }
        }
        UIImage *icon = [GenerateImageUtils generateTintedImgWithImage:[weakSelf imageName:@"Conversation/ContextMenu/Revoke"] color:weakSelf.config.contextMenu.primaryColor backgroundColor:nil];
        return [WKMessageLongMenusItem initWithTitle:LLangW(@"撤回", weakSelf) icon:icon onTap:^(id<WKConversationContext> context){
            [[WKMessageManager shared] revokeMessage:message complete:^(NSError * _Nonnull error) {
                if(error) {
                    [[WKNavigationManager shared].topViewController.view showMsg:error.domain];
                }
            }];
        }];
    } category:WKPOINT_CATEGORY_MESSAGE_LONGMENUS sort:3000];
    
"""

# ---------- 2. revokeRemind 默认值 false -> true ----------
OLD_REVOKE_REMIND = """-(BOOL)revokeRemind:(WKChannel*)channel {
    WKChannelInfo *channelInfo = [[WKSDK shared].channelManager getChannelInfo:channel];
    if(channelInfo) {
        return [channelInfo settingForKey:WKChannelExtraKeyRevokeRemind defaultValue:false];
    }
    return false;
}"""

NEW_REVOKE_REMIND = """-(BOOL)revokeRemind:(WKChannel*)channel {
    WKChannelInfo *channelInfo = [[WKSDK shared].channelManager getChannelInfo:channel];
    if(channelInfo) {
        // Milo: 默认开启撤回提醒，撤回后显示「消息已撤回」而不是直接删除消息
        return [channelInfo settingForKey:WKChannelExtraKeyRevokeRemind defaultValue:true];
    }
    return true;
}"""

# ---------- 3. 单聊 syncMessageExtra 命令缺频道参数，导致已读回执同步不到 ----------
OLD_SYNC_EXTRA = """        WKChannel *channel = [[WKChannel alloc] initWith:param[@"channel_id"] channelType:[param[@"channel_type"] intValue]];
        [[WKSDK shared].chatManager syncMessageExtra:channel complete:nil];"""

NEW_SYNC_EXTRA = """        // Milo: 单聊下发的 syncMessageExtra 命令不带频道参数，回退到当前打开的会话，否则对端已读永远同步不到、双钩不出现
        NSString *miloChannelID = param[@"channel_id"];
        NSString *miloChannelType = param[@"channel_type"];
        if((miloChannelID == nil || [miloChannelID isEqualToString:@""]) && [WKApp shared].currentChatChannel) {
            miloChannelID = [WKApp shared].currentChatChannel.channelId;
            miloChannelType = [NSString stringWithFormat:@"%d",[WKApp shared].currentChatChannel.channelType];
        }
        if(miloChannelID && ![miloChannelID isEqualToString:@""]) {
            WKChannel *channel = [[WKChannel alloc] initWith:miloChannelID channelType:[miloChannelType intValue]];
            [[WKSDK shared].chatManager syncMessageExtra:channel complete:nil];
        }"""


def patch_replace(path, old, new, label):
    try:
        src = open(path, encoding="utf-8").read()
    except IOError as e:
        print("MILO_PATCH_FAIL %s (%s) read: %s" % (path, label, e))
        return False
    count = src.count(old)
    if count != 1:
        print("MILO_PATCH_FAIL %s (%s) anchor_count=%d" % (path, label, count))
        return False
    open(path, "w", encoding="utf-8").write(src.replace(old, new, 1))
    print("MILO_PATCH_OK %s (%s)" % (path, label))
    return True


ok = True

# 1. 撤回菜单（插到「转发」之前，保持官方菜单顺序）
ok = patch_replace(APP, FORWARD_ANCHOR, REVOKE_MENU + FORWARD_ANCHOR, "revoke-longmenu") and ok

# 2. 撤回提醒默认开启
ok = patch_replace(SETTING, OLD_REVOKE_REMIND, NEW_REVOKE_REMIND, "revoke-remind-default") and ok

# 3. 已读回执同步（单聊 CMD 无频道参数时用当前会话兜底）
ok = patch_replace(SYSMSG, OLD_SYNC_EXTRA, NEW_SYNC_EXTRA, "readed-extra-sync") and ok

if not ok:
    print("MILO_PATCH_ABORT")
    sys.exit(1)
print("MILO_PATCH_DONE")
