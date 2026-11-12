#processes retirements
import random

def retirement_probability(driver):
    age = driver.age
    base_prob = 0.0

    if age < 35.0:
        base_prob = 0.0
    elif age < 38.0:
        base_prob = 0.02
    elif age < 42.0:
        base_prob = 0.075
    elif age < 44.0:
        base_prob = 0.15
    else:
        base_prob = 0.30

    performance_facor = min(1.5, max(0.5, (driver.final_standings_pos if not None else 37.0) / 15.0))

    return base_prob * performance_facor
    

def process_retirements(state, rng):
    rng = random.Random(rng)

    retired = []

    for driver in list(state.drivers.values()):
        prob = retirement_probability(driver)

        if rng.random() < prob:
            retired.append(driver)

            state.remove_driver(driver.id)

    return retired
