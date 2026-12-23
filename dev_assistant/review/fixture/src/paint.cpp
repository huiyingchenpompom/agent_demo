#include "contract.hpp"

bool preview::paintResult(int part, int activePart, int replyGen, int activeGen) {
    return canApply(part, activePart, replyGen, activeGen);
}
