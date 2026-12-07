# Навчальний приклад G01-04.
amounts = [800, 1000, 1200]
count = 0
total = 0
for amount in amounts:
    total = total + amount
    if amount >= 1000:
        count = count + 1
print(count)
print(total)
