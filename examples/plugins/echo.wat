(module
  (import "wasi_snapshot_preview1" "args_sizes_get"
    (func $args_sizes_get (param i32 i32) (result i32)))
  (import "wasi_snapshot_preview1" "args_get"
    (func $args_get (param i32 i32) (result i32)))
  (import "wasi_snapshot_preview1" "fd_write"
    (func $fd_write (param i32 i32 i32 i32) (result i32)))
  (memory (export "memory") 1)
  (func (export "_start")
    ;; Fetch argv pointers and buffer size from WASI.
    (i32.store (i32.const 16000) (i32.const 0))
    (i32.store (i32.const 16004) (i32.const 0))
    (drop (call $args_sizes_get (i32.const 16000) (i32.const 16004)))
    (drop (call $args_get (i32.const 16008) (i32.const 16016)))
    ;; argv[1] is the JSON request. argv[0] is the 13-byte name "ultron-plugin".
    ;; The total argv buffer includes both NUL terminators, so payload length = total - 15.
    (i32.store (i32.const 40000) (i32.load (i32.const 16012)))
    (i32.store (i32.const 40004) (i32.sub (i32.load (i32.const 16004)) (i32.const 15)))
    (i32.store (i32.const 40008) (i32.const 0))
    (drop (call $fd_write (i32.const 1) (i32.const 40000) (i32.const 1) (i32.const 40008)))
  )
)
