struct Frame {
    int id;
    bool writeOk;
};

bool persistImage(Frame frame);
void markAvailable(int id);
void keepPending(int id);
void handleFrame(Frame frame);
void drainQueue(Frame frame);
void captureDone(Frame frame);
