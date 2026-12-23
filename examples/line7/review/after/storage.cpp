#include "pipeline.hpp"

int publishedId = -1;
int pendingId = -1;

bool persistImage(Frame frame) { return frame.writeOk; }
void markAvailable(int id) { publishedId = id; }
void keepPending(int id) { pendingId = id; }
