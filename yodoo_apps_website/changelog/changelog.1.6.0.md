Removed the dedicated `yodoo_apps_website.sync_branch_service` worker pool. `branch_sync` tasks now run on the `default` channel of `generic_task_queue`; `_singleton` keeps them one at a time.
`yodoo_apps_website` no longer needs to be listed in `server_wide_modules`. Remove it from there after updating the module. `generic_background_service` and `generic_task_queue` stay.
Migration moves unfinished `branch_sync` tasks from the `yodoo_sync_branch` channel to `default`, so waiting `source_sync` parents can finish and can be queued again.
