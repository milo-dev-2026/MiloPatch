#!/usr/bin/env python3
# Milo: clear conversation unread on enter + sync app icon badge
import sys

VIEW = "Modules/WuKongBase/WuKongBase/Classes/Sections/Conversation/WKConversationView.m"
LIST = "Modules/WuKongBase/WuKongBase/Classes/Sections/ConversationList/WKConversationListVC.m"

NEW_VIEW = """-(void) requestSetUnreadIfNeed {
    WKConversation *conversation = [[WKSDK shared].conversationManager getConversation:self.channel];
    if(!conversation) {
        return;
    }
    uint32_t messageSeq = 0;
    if(self.messageListView.lastMessage) {
        messageSeq = self.messageListView.lastMessage.messageSeq;
    }
    // Milo: clear local unread right after entering the conversation
    [[WKSDK shared].conversationManager setConversationUnreadCount:self.channel unread:0];
    // Milo: always report 0 so server side unread is cleared too
    [[WKMessageManager shared] conversationSetUnread:self.channel unread:0 messageSeq:messageSeq complete:nil];
}"""

NEW_LIST = """-(void) refreshBadge {
    NSInteger unreadCount = [self.conversationListVM getAllUnreadCount];
    if(unreadCount>0) {
        self.tabBarItem.badgeValue = [NSString stringWithFormat:@"%ld",(long)unreadCount];
    }else {
        self.tabBarItem.badgeValue = nil;
    }
    // Milo: keep home screen icon badge in sync, clears when unread is 0
    [UIApplication sharedApplication].applicationIconBadgeNumber = unreadCount;
}"""

def replace_method(src, sig, new_method):
    i = src.find(sig)
    if i < 0:
        return src, False
    j = src.find("{", i)
    if j < 0:
        return src, False
    depth = 0
    k = j
    while k < len(src):
        c = src[k]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                break
        k += 1
    return src[:i] + new_method + src[k + 1:], True

ok = True
for path, sig, body in ((VIEW, "-(void) requestSetUnreadIfNeed", NEW_VIEW),
                        (LIST, "-(void) refreshBadge", NEW_LIST)):
    src = open(path, encoding="utf-8").read()
    out, done = replace_method(src, sig, body)
    if not done:
        print("MILO_PATCH_FAIL " + path + " sig=" + sig)
        ok = False
        continue
    open(path, "w", encoding="utf-8").write(out)
    print("MILO_PATCH_OK " + path)

if not ok:
    sys.exit(1)
print("MILO_PATCH_DONE")
