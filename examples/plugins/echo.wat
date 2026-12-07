(module
  (import "wasi_snapshot_preview1" "fd_read"
    (func $fd_read (param i32 i32 i32 i32) (result i32)))
  (import "wasi_snapshot_preview1" "fd_write"
    (func $fd_write (param i32 i32 i32 i32) (result i32)))
  (memory (export "memory") 1)
  (func (export "_start")
    ;; Read one JSON request from stdin into memory[0..16000].
    (i32.store (i32.const 16000) (i32.const 0))
    (i32.store (i32.const 16004) (i32.const 16000))
    (i32.store (i32.const 16008) (i32.const 0))
    (drop (call $fd_read (i32.const 0) (i32.const 16000) (i32.const 1) (i32.const 16008)))
    ;; Echo exactly the number of bytes read to stdout.
    (i32.store (i32.const 16004) (i32.load (i32.const 16008)))
    (drop (call $fd_write (i32.const 1) (i32.const 16000) (i32.const 1) (i32.const 16012)))
  )
)
