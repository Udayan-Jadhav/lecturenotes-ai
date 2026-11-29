# Reads pause_log.txt and prints the largest gap between two timestamps.
t = [float(x) for x in open("pause_log.txt")]
gaps = [b - a for a, b in zip(t, t[1:])]
print("largest gap (s):", max(gaps), "normal gap is about 0.1 s")
