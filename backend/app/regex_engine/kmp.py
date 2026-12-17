# fail[i] = longueur du plus long bord de pattern[:i+1]
def failure_function(pattern):
    m = len(pattern)
    fail = [0] * m
    k = 0
    for i in range(1, m):
        while k > 0 and pattern[i] != pattern[k]:
            k = fail[k - 1]
        if pattern[i] == pattern[k]:
            k += 1
        fail[i] = k
    return fail


# remplace l'AFD quand le motif est un simple littéral (whale, white whale)
class KMP:
    def __init__(self, pattern):
        if not pattern:
            raise ValueError("KMP needs a non-empty pattern")
        self.pattern = pattern
        self.fail = failure_function(pattern)

    def search(self, text):
        pat, fail, m = self.pattern, self.fail, len(self.pattern)
        j = 0
        for b in text:
            while j > 0 and b != pat[j]:
                j = fail[j - 1]
            if b == pat[j]:
                j += 1
                if j == m:
                    return True
        return False
