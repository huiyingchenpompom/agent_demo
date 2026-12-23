#include "pipeline.hpp"

void handleFrame(Frame frame) {
    markAvailable(frame.id);
    if (!persistImage(frame)) {
        keepPending(frame.id);
        return;
    }
}
