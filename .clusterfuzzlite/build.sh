#!/bin/bash -eu

export PYTHONPATH="${SRC}/location-moving${PYTHONPATH:+:${PYTHONPATH}}"

for fuzzer in $(find "$SRC" -name '*_fuzzer.py'); do
  fuzzer_basename=$(basename -s .py "$fuzzer")
  fuzzer_package="${fuzzer_basename}.pkg"
  pyinstaller --distpath "$OUT" --onefile --name "$fuzzer_package" "$fuzzer"
  cat > "$OUT/${fuzzer_basename}" << WRAPPER
#!/bin/bash
exec "\$(dirname "\$0")/${fuzzer_package}" "\$@"
WRAPPER
  chmod +x "$OUT/${fuzzer_basename}"
done
