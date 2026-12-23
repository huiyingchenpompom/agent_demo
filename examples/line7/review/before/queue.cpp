#include "pipeline.hpp"

void drainQueue(Frame frame) {
    handleFrame(frame);
}

void captureDone(Frame frame) {
    drainQueue(frame);
}
