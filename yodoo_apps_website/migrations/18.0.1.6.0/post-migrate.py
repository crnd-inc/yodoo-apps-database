def migrate(cr, version):
    cr.execute("""
        UPDATE generic_task_queue_task
           SET channel = 'default'
         WHERE channel = 'yodoo_sync_branch'
           AND (
               state IN ('pending', 'assigned', 'running', 'stuck')
               OR (
                   state = 'failed'
                   AND retry_policy = 'retry_any'
                   AND retry_count < max_retries
               )
           )
    """)
