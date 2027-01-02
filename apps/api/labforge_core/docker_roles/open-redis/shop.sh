#!/bin/bash
# Keeps the data of a small tea shop moving, as a website would: carts on one server, logged-in
# customers on the other. All people are made up, and the addresses are ones that nobody uses.
people=("Amina Yusuf" "Peter Lang" "Grace Otieno" "Tomas Berg" "Ines Moreira" "Kofi Mensah" "Lena Fischer" "Ravi Menon"
        "Sofia Ricci" "Jonas Eklund" "Mei Tanaka" "Omar Haddad" "Clara Novak" "David Mwangi" "Elif Demir" "Hugo Laurent")
goods=("Green tea 100 g" "Black tea 250 g" "Mint tea 50 g" "Teapot, blue" "Mug, white" "Tea strainer" "Honey, small" "Gift box")

customer() { id=$((1030 + RANDOM % ${#people[@]})); name=${people[id - 1030]}; }

cart() {
    customer
    case $((RANDOM % 8)) in
        0) # Pays. The cart goes away, and the next one starts empty.
            [ "$id" = 1042 ] || printf 'DEL cart:%s\nINCR shop:orders-today\n' "$id" ;;
        1) printf 'HDEL cart:%s "%s"\n' "$id" "${goods[1 + RANDOM % 7]}" ;;
        *) printf 'HSET cart:%s customer "%s" changed "%s"\nHINCRBY cart:%s "%s" 1\n' \
               "$id" "$name" "$(date '+%F %T')" "$id" "${goods[RANDOM % 8]}" ;;
    esac
}

session() {
    customer
    key=session:$(od -An -N12 -tx1 /dev/urandom | tr -d ' \n')
    mail=$(tr 'A-Z ' 'a-z.' <<< "$name")@mail.example
    printf 'HSET %s customer %s name "%s" mail %s address 198.51.100.%s login "%s"\nEXPIRE %s 1800\n' \
        "$key" "$id" "$name" "$mail" "$((id - 1000))" "$(date '+%F %T')" "$key"
}

until redis-cli ping >/dev/null 2>&1; do sleep 1; done
if [ "$SHOP_PART" = sessions ]; then
    change=session
else
    change=cart
    redis-cli hset cart:1042 customer "${people[12]}" "Green tea 100 g" 3 "Mug, white" 1 >/dev/null
fi
for _ in $(seq 1 60); do $change; done | redis-cli >/dev/null
while true; do
    { $change; echo "SET shop:last-visit $(date +%s)"; } | redis-cli >/dev/null 2>&1 || true
    sleep $((2 + RANDOM % 6))
done
