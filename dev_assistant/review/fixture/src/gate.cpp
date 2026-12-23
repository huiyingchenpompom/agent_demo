#include "contract.hpp"

bool preview::canApply(int part, int activePart, int replyGen, int activeGen) {
    return part == activePart && replyGen == activeGen;
}
