#include "contract.hpp"

bool preview::onReply(int part, int activePart, int replyGen, int activeGen) {
    return paintResult(part, activePart, replyGen, activeGen);
}

// Same leaf name, intentionally unrelated to the production overload.
namespace other {
bool canApply(int part) { return part != 0; }
bool accepted(int part) { return canApply(part); }
}
