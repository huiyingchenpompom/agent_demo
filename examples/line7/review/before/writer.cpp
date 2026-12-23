#include "pipeline.hpp"

void handleFrame(Frame frame) {
    if (!persistImage(frame)) {
        keepPending(frame.id);
        return;
    }
    markAvailable(frame.id);
}
