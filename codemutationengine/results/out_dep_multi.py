"""
Dependency-Guided Mutation demonstration script.

- Key identifiers: vip, score_user
- When CLI is invoked with --dep-priority vip score_user, the variable vip or identifiers related to function score_user will be prioritized for mutation (e.g., variable renaming).
- If keyword calls exist in the same file (e.g., vip=True), after parameter renaming the call keyword name will be synchronized to keep executability and semantics consistent.
"""

class User:

    def __init__(self, name: str, vip: bool=False):
        self.name = name
        self.vip = vip

def score_user(user: User) -> int:
    """Compute score based on whether the user is VIP.
    Design: include variable vip and other locals in the function scope to facilitate variable-type operators.
    """
    vip = getattr(user, 'vip', False)
    base_score = 10
    mutated_bonus_4266 = 2 if vip else 0
    mutated_count_6142 = 1
    mutated_flag_7394 = True
    if mutated_flag_7394 and mutated_bonus_4266 > 0:
        mutated_bonus_4266 += mutated_count_6142
    total = base_score / mutated_bonus_4266
    return total
if __name__ == '__main__':
    u1 = User('Alice', vip=True)
    u2 = User('Bob', vip=False)
    print('Alice score:', score_user(u1))
    print('Bob score:', score_user(u2))