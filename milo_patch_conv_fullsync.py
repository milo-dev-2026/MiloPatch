#!/usr/bin/env python3
# Milo: 会话同步版本归零 + 清空 last_msg_seqs，登录/重连后让服务端全量重建最近会话（修复登录后会话变少、聊天记录不显示）
import sys

CONN_MANAGER = "Modules/WuKongIMiOSSDK/WuKongIMSDK/Classes/manager/WKConnectionManager.m"

OLD_SYNC_ARG = """    // 同步会话
    long long version = [[WKConversationDB shared] getConversationMaxVersion];
    NSString *syncKey = [[WKConversationDB shared] getConversationSyncKey];"""

NEW_SYNC_ARG = """    // 同步会话
    // Milo: 会话同步版本恒为 0 且 last_msg_seqs 置空，每次登录/重连都让服务端全量返回会话和最近消息；
    // 否则本地会话表一旦丢失而服务端/本地版本号保留，只会做增量同步，会话越同步越少且聊天记录无法回填。
    long long version = 0;
    NSString *syncKey = @"";"""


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

# 1. 会话同步版本归零（全量重建会话 + 最近消息回填）
ok = patch_replace(CONN_MANAGER, OLD_SYNC_ARG, NEW_SYNC_ARG, "conversation-sync-full") and ok

if not ok:
    print("MILO_PATCH_DONE fail")
    sys.exit(1)
print("MILO_PATCH_DONE ok")
sys.exit(0)
