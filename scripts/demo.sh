#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# Run after dotnet build. The committed digest is a test vector only.
cli=(dotnet src/Kdaf.Cli/bin/Debug/net10.0/kdaf.dll)
product=(dotnet examples/checkout/bin/Debug/net10.0/Checkout.dll)
spec=examples/shipping/changes/SHIP-01/acceptance.json
pin=edd5195ed1350bcaa9b70df2a8d19ea43ee00f0508a6fbc04b4afed75f713aef
mkdir -p .kdaf
out=$(mktemp -d .kdaf/demo.XXXXXXXX)
"${cli[@]}" check examples/shipping
"${cli[@]}" inputs "$spec" "$pin" > "$out/inputs.json"

echo 'До изменения ожидаем отказ на 3000, 3001, 4200 и 4999.'
"${product[@]}" before < "$out/inputs.json" > "$out/before.json"
status=0
"${cli[@]}" verify "$spec" "$pin" "$out/before.json" || status=$?
if [[ "$status" != 1 ]]; then
    echo "Ожидался код 1, получен $status" >&2
    exit 1
fi

echo 'После изменения ожидаем прохождение всех сценариев.'
"${product[@]}" after < "$out/inputs.json" > "$out/after.json"
"${cli[@]}" verify "$spec" "$pin" "$out/after.json"
echo "Входы и наблюдения сохранены в $out"
