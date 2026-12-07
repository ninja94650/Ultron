(module
  (import "wasi_snapshot_preview1" "args_sizes_get"
    (func $args_sizes_get (param i32 i32) (result i32)))
  (import "wasi_snapshot_preview1" "args_get"
    (func $args_get (param i32 i32) (result i32)))
  (import "wasi_snapshot_preview1" "fd_write"
    (func $fd_write (param i32 i32 i32 i32) (result i32)))
  (memory (export "memory") 1)
  (func (export "_start")
    (local $argc i32)
    (local $index i32)
    (local $candidate i32)
    (local $arg_ptr i32)
    (local $arg_len i32)
    (if (i32.ne (call $args_sizes_get (i32.const 16000) (i32.const 16004)) (i32.const 0))
      (then unreachable))
    (if (i32.ne (call $args_get (i32.const 16008) (i32.const 16032)) (i32.const 0))
      (then unreachable))
    (local.set $argc (i32.load (i32.const 16000)))
    (local.set $index (i32.const 0))
    (block $found
      (loop $scan_args
        (br_if $found (i32.ge_u (local.get $index) (local.get $argc)))
        (local.set $candidate
          (i32.load
            (i32.add (i32.const 16008)
              (i32.mul (local.get $index) (i32.const 4)))))
        (if (i32.eq (i32.load8_u (local.get $candidate)) (i32.const 123))
          (then
            (local.set $arg_ptr (local.get $candidate))
            (br $found)))
        (local.set $index (i32.add (local.get $index) (i32.const 1)))
        (br $scan_args)
      )
    )
    (if (i32.eqz (local.get $arg_ptr)) (then unreachable))
    (local.set $arg_len (i32.const 0))
    (block $done
      (loop $scan_json
        (br_if $done (i32.eqz (i32.load8_u (local.get $arg_ptr))))
        (local.set $arg_ptr (i32.add (local.get $arg_ptr) (i32.const 1)))
        (local.set $arg_len (i32.add (local.get $arg_len) (i32.const 1)))
        (br $scan_json)
      )
    )
    (i32.store (i32.const 40000) (i32.sub (local.get $arg_ptr) (local.get $arg_len)))
    (i32.store (i32.const 40004) (local.get $arg_len))
    (i32.store (i32.const 40008) (i32.const 0))
    (drop (call $fd_write (i32.const 1) (i32.const 40000) (i32.const 1) (i32.const 40008)))
  )
)
