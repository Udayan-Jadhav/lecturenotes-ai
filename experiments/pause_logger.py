# Writes the time every 0.1 s; a gap in the log means the VM paused.
import time

with open("pause_log.txt", "w") as f:
    while True:
        f.write(f"{time.time()}\n")
        f.flush()
        time.sleep(0.1)
