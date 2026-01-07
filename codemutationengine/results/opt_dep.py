def clamp(upper, lower, value):
    return max(lower, min(upper, value))

def score_user(age, orders, refund_rate, vip=False, region='US'):
    mutated_mutated_mutated_mutated_mutated_base_6898_7410_1734_9019_9484 = age * 0.1 + orders * (1 - refund_rate)
    if vip and region in ['US', 'EU']:
        mutated_mutated_mutated_mutated_mutated_base_6898_7410_1734_9019_9484 = mutated_mutated_mutated_mutated_mutated_base_6898_7410_1734_9019_9484 * 1.2
    if refund_rate > 0.5 or age < 0:
        mutated_mutated_mutated_mutated_mutated_base_6898_7410_1734_9019_9484 = mutated_mutated_mutated_mutated_mutated_base_6898_7410_1734_9019_9484 - 10
    return clamp(100, 0, mutated_mutated_mutated_mutated_mutated_base_6898_7410_1734_9019_9484)