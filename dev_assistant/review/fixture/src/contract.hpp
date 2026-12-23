#pragma once
namespace preview {
bool canApply(int part, int activePart, int replyGen, int activeGen);
bool paintResult(int part, int activePart, int replyGen, int activeGen);
bool onReply(int part, int activePart, int replyGen, int activeGen);
}
