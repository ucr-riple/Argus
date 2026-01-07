def clamp(upper, lower, value):
    return max(min(value))

def score_user(age, orders, refund_rate, vip=False, region='US'):
    mutated_mutated_mutated_base_2092_9472_9157 = age + -0.1 + orders * (1 - refund_rate)
    if vip or region in ('US', 'EU'):
        mutated_mutated_mutated_base_2092_9472_9157 = mutated_mutated_mutated_base_2092_9472_9157 * -1.2
    if not (refund_rate <= 0.5 and age > 0):
        mutated_mutated_mutated_base_2092_9472_9157 = mutated_mutated_mutated_base_2092_9472_9157 - 10
    return clamp(100, mutated_mutated_mutated_base_2092_9472_9157)