import unittest
from unittest.mock import patch, MagicMock, mock_open, call
import os
import sys
import configparser
from io import StringIO
import datetime # For mocking datetime.now()

# Add the directory containing snapper-rollback.py to the Python path
# This allows us to import it directly.
# Assuming test_snapper_rollback.py is in the same directory as snapper_rollback.py
current_script_dir = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, current_script_dir)

# Mock btrfsutil before importing snapper_rollback, as it's a dependency
# that might not be in the test environment.
# All its usages will be patched/mocked in the actual tests anyway.
mock_btrfsutil = MagicMock()
mock_btrfsutil.BtrfsUtilError = type('BtrfsUtilError', (Exception,), {})
sys.modules['btrfsutil'] = mock_btrfsutil

import snapper_rollback # The script itself

class TestSnapperRollback(unittest.TestCase):

    def setUp(self):
        """
        Common setup for all tests.
        This method is called before each test function.
        """
        # Redirect stdout to capture print statements (e.g., from LOG) if needed
        # self.captured_output = StringIO()
        # sys.stdout = self.captured_output

        # Reset any globally modified state in snapper_rollback if necessary
        # For example, if snapper_rollback.LOG handlers are added/modified by tests
        # For now, assume snapper_rollback is relatively stateless or mocks handle state.

        # Common mock objects can be initialized here if they are used across many tests
        # and need similar default configurations.

        # Ensure that any mocks set up with 'with patch(...)' in test methods
        # are cleaned up automatically after each test.

        pass

    def tearDown(self):
        """
        Common teardown for all tests.
        This method is called after each test function.
        """
        # Restore stdout
        # sys.stdout = sys.__stdout__
        pass

    def create_mock_config(self, data):
        """
        Helper to create a mock configparser object from a dictionary.
        Alternatively, creates a temporary config file and returns its path.
        """
        config = configparser.ConfigParser()
        for section, options in data.items():
            config.add_section(section)
            for key, value in options.items():
                config.set(section, key, str(value))
        return config

    def create_temp_config_file(self, content_dict):
        """
        Creates a temporary config file with content from a dictionary.
        Returns a NamedTemporaryFile object (which has a .name attribute for the path).
        The file will be deleted when closed. Use in a 'with' statement.
        """
        import tempfile
        config = configparser.ConfigParser()
        for section, options in content_dict.items():
            config.add_section(section)
            for key, value in options.items():
                config.set(section, key, str(value))

        temp_file = tempfile.NamedTemporaryFile(mode='w', delete=False)
        config.write(temp_file)
        temp_file.close()
        return temp_file.name


    # --- Tests for snapper_rollback.parse_args ---
    def test_parse_args_snap_id_only(self):
        # Let's test the actual parse_args function from the script
        test_args = ['123']
        with patch.object(sys, 'argv', ['snapper_rollback.py'] + test_args): # Use renamed script
            args = snapper_rollback.parse_args()
            self.assertEqual(args.snap_id, '123')
            self.assertFalse(args.dry_run)
            self.assertEqual(args.config, '/etc/snapper-rollback.conf')

    def test_parse_args_snap_id_and_dry_run(self):
        test_args = ['456', '--dry-run']
        with patch.object(sys, 'argv', ['snapper-rollback.py'] + test_args):
            args = snapper_rollback.parse_args()
            self.assertEqual(args.snap_id, '456')
            self.assertTrue(args.dry_run)
            self.assertEqual(args.config, '/etc/snapper-rollback.conf')

    def test_parse_args_custom_config(self):
        test_args = ['789', '-c', '/tmp/myconfig.conf']
        with patch.object(sys, 'argv', ['snapper-rollback.py'] + test_args):
            args = snapper_rollback.parse_args()
            self.assertEqual(args.snap_id, '789')
            self.assertEqual(args.config, '/tmp/myconfig.conf')

    def test_parse_args_missing_snap_id(self):
        test_args = [] # Missing snap_id
        # argparse prints to stderr and exits, so we check for SystemExit
        with patch.object(sys, 'argv', ['snapper-rollback.py'] + test_args), \
             patch('sys.stderr', new_callable=StringIO) as mock_stderr:
            with self.assertRaises(SystemExit):
                snapper_rollback.parse_args()
            self.assertIn("arguments are required: SNAPID", mock_stderr.getvalue())


    # --- Tests for snapper_rollback.read_config ---
    def test_read_config_success(self):
        config_content = {
            "root": {
                "mountpoint": "/btrfs",
                "subvol_main": "@",
                "subvol_snapshots": "@snapshots",
                "dev": "/dev/sdb1"
            }
        }
        temp_config_path = self.create_temp_config_file(config_content)
        try:
            config = snapper_rollback.read_config(temp_config_path)
            self.assertEqual(config.get("root", "mountpoint"), "/btrfs")
            self.assertEqual(config.get("root", "subvol_main"), "@")
            self.assertEqual(config.get("root", "subvol_snapshots"), "@snapshots")
            self.assertEqual(config.get("root", "dev"), "/dev/sdb1")
        finally:
            os.remove(temp_config_path)

    def test_read_config_file_not_found(self):
        # ConfigParser.read() doesn't raise error for missing file, just returns empty list.
        # The script would fail later when trying to get values.
        # Let's test that get() fails as expected.
        config = snapper_rollback.read_config("/non/existent/file.conf")
        with self.assertRaises(configparser.NoSectionError):
            config.get("root", "mountpoint")

    def test_read_config_missing_key(self):
        config_content = {
            "root": { # Missing subvol_main
                "mountpoint": "/btrfs",
                "subvol_snapshots": "@snapshots"
            }
        }
        temp_config_path = self.create_temp_config_file(config_content)
        try:
            config = snapper_rollback.read_config(temp_config_path)
            self.assertEqual(config.get("root", "mountpoint"), "/btrfs") # This should pass
            with self.assertRaises(configparser.NoOptionError):
                config.get("root", "subvol_main")
        finally:
            os.remove(temp_config_path)

    def test_read_config_optional_dev_key_absent(self):
        config_content = {
            "root": {
                "mountpoint": "/btrfs",
                "subvol_main": "@",
                "subvol_snapshots": "@snapshots"
                # dev is missing
            }
        }
        temp_config_path = self.create_temp_config_file(config_content)
        try:
            config = snapper_rollback.read_config(temp_config_path)
            self.assertEqual(config.get("root", "mountpoint"), "/btrfs")
            with self.assertRaises(configparser.NoOptionError): # Querying for non-existent optional key
                config.get("root", "dev")
            # The script handles this NoOptionError for 'dev' specifically in main()
        finally:
            os.remove(temp_config_path)

    # --- Tests for User Confirmation (within main flow) ---
    # These will be part of testing the main() function as input() is called there.

    # --- Tests for snapper_rollback.ensure_dir ---
    @patch('os.makedirs')
    @patch('os.path.isdir')
    def test_ensure_dir_creates_dir(self, mock_isdir, mock_makedirs):
        mock_isdir.return_value = False
        snapper_rollback.ensure_dir("/test/dir")
        mock_isdir.assert_called_once_with("/test/dir")
        mock_makedirs.assert_called_once_with("/test/dir")

    @patch('os.makedirs')
    @patch('os.path.isdir')
    def test_ensure_dir_does_not_create_if_exists(self, mock_isdir, mock_makedirs):
        mock_isdir.return_value = True
        snapper_rollback.ensure_dir("/test/dir")
        mock_isdir.assert_called_once_with("/test/dir")
        mock_makedirs.assert_not_called()

    @patch('os.makedirs')
    @patch('os.path.isdir')
    def test_ensure_dir_dry_run(self, mock_isdir, mock_makedirs):
        mock_isdir.return_value = False
        with patch.object(snapper_rollback.LOG, 'info') as mock_log_info:
            snapper_rollback.ensure_dir("/test/dir", dry_run=True)
            mock_isdir.assert_called_once_with("/test/dir")
            mock_makedirs.assert_not_called()
            mock_log_info.assert_called_once_with("mkdir -p '/test/dir'")

    @patch('os.makedirs', side_effect=OSError("Creation failed"))
    @patch('os.path.isdir')
    def test_ensure_dir_creation_fails(self, mock_isdir, mock_makedirs):
        mock_isdir.return_value = False
        with patch.object(snapper_rollback.LOG, 'fatal') as mock_log_fatal:
            with self.assertRaises(OSError):
                snapper_rollback.ensure_dir("/test/dir")
            mock_log_fatal.assert_called_once()
            self.assertIn("error creating dir '/test/dir'", mock_log_fatal.call_args[0][0])


    # --- Tests for snapper_rollback.mount_subvol_id5 ---
    @patch('snapper_rollback.ensure_dir')
    @patch('os.path.ismount')
    @patch('os.system')
    def test_mount_subvol_id5_already_mounted(self, mock_os_system, mock_ismount, mock_ensure_dir):
        mock_ismount.return_value = True
        snapper_rollback.mount_subvol_id5("/mnt/target", source="/dev/sda1")
        mock_ensure_dir.assert_called_once_with("/mnt/target", dry_run=False)
        mock_ismount.assert_called_once_with("/mnt/target")
        mock_os_system.assert_not_called()

    @patch('snapper_rollback.ensure_dir')
    @patch('os.path.ismount')
    @patch('os.system', return_value=0) # Mount succeeds
    def test_mount_subvol_id5_mount_success(self, mock_os_system, mock_ismount, mock_ensure_dir):
        mock_ismount.return_value = False
        snapper_rollback.mount_subvol_id5("/mnt/target", source="/dev/sda1")
        mock_ensure_dir.assert_called_once_with("/mnt/target", dry_run=False)
        mock_ismount.assert_called_once_with("/mnt/target")
        mock_os_system.assert_called_once_with("mount -o subvolid=5 /dev/sda1 /mnt/target")

    @patch('snapper_rollback.ensure_dir')
    @patch('os.path.ismount')
    @patch('os.system', return_value=1) # Mount fails
    def test_mount_subvol_id5_mount_failure(self, mock_os_system, mock_ismount, mock_ensure_dir):
        mock_ismount.return_value = False
        with self.assertRaises(OSError) as cm:
            snapper_rollback.mount_subvol_id5("/mnt/target", source="/dev/sda1")
        self.assertIn("unable to mount /mnt/target", str(cm.exception))
        mock_ensure_dir.assert_called_once_with("/mnt/target", dry_run=False)
        mock_ismount.assert_called_once_with("/mnt/target")
        mock_os_system.assert_called_once_with("mount -o subvolid=5 /dev/sda1 /mnt/target")

    @patch('snapper_rollback.ensure_dir')
    @patch('os.path.ismount')
    @patch('os.system')
    def test_mount_subvol_id5_no_source_implies_root_mount(self, mock_os_system, mock_ismount, mock_ensure_dir):
        mock_ismount.return_value = False
        mock_os_system.return_value = 0
        snapper_rollback.mount_subvol_id5("/mnt/target", source=None) # source is empty string if None
        mock_os_system.assert_called_once_with("mount -o subvolid=5  /mnt/target")


    @patch('snapper_rollback.ensure_dir')
    @patch('os.path.ismount')
    @patch('os.system')
    @patch.object(snapper_rollback.LOG, 'info')
    def test_mount_subvol_id5_dry_run(self, mock_log_info, mock_os_system, mock_ismount, mock_ensure_dir):
        mock_ismount.return_value = False
        snapper_rollback.mount_subvol_id5("/mnt/target", source="/dev/sda1", dry_run=True)
        mock_ensure_dir.assert_called_once_with("/mnt/target", dry_run=True)
        mock_ismount.assert_called_once_with("/mnt/target")
        mock_os_system.assert_not_called() # Actual mount command not run
        # Check that the command was logged
        self.assertTrue(any("mount -o subvolid=5 /dev/sda1 /mnt/target" in s_call[0][0] for s_call in mock_log_info.call_args_list))


    # --- Tests for snapper_rollback.rollback ---
    @patch('os.rename')
    @patch('btrfsutil.create_snapshot')
    @patch('btrfsutil.set_default_subvolume')
    @patch.object(snapper_rollback.LOG, 'info')
    @patch.object(snapper_rollback.LOG, 'error') # For potential error logging during revert
    @patch.object(snapper_rollback.LOG, 'warning') # For potential warning logging during revert
    def test_rollback_success(self, mock_log_warning, mock_log_error, mock_log_info, mock_set_default, mock_create_snapshot, mock_rename):
        snapper_rollback.rollback("main_path", "new_name_path", "rollback_src_path", "/dev/sdb1")
        mock_rename.assert_called_once_with("main_path", "new_name_path")
        mock_create_snapshot.assert_called_once_with("rollback_src_path", "main_path")
        mock_set_default.assert_called_once_with("main_path") # Path object not string
        self.assertTrue(any("Rollback to rollback_src_path complete" in s_call[0][0] for s_call in mock_log_info.call_args_list))

    @patch('os.rename')
    @patch('btrfsutil.create_snapshot')
    @patch('btrfsutil.set_default_subvolume')
    @patch.object(snapper_rollback.LOG, 'info')
    def test_rollback_dry_run(self, mock_log_info, mock_set_default, mock_create_snapshot, mock_rename):
        snapper_rollback.rollback("main_path", "new_name_path", "rollback_src_path", "/dev/sdb1", dry_run=True)
        mock_rename.assert_not_called()
        mock_create_snapshot.assert_not_called()
        mock_set_default.assert_not_called()
        # Check for log messages
        log_calls = [c[0][0] for c in mock_log_info.call_args_list]
        self.assertIn("mv main_path new_name_path", log_calls)
        self.assertIn("btrfs subvolume snapshot rollback_src_path main_path", log_calls)
        self.assertIn("btrfs subvolume set-default main_path", log_calls)
        self.assertTrue(any("[DRY-RUN MODE] Rollback to rollback_src_path complete" in s_call for s_call in log_calls))

    @patch('os.rename', side_effect=FileNotFoundError("File not found"))
    @patch.object(snapper_rollback.LOG, 'fatal')
    def test_rollback_rename_fails_filenotfound(self, mock_log_fatal, mock_rename):
        # This specific error is caught and a specific message is logged
        snapper_rollback.rollback("main_path", "new_name_path", "rollback_src_path", "/dev/sdb1")
        mock_rename.assert_called_once_with("main_path", "new_name_path")
        mock_log_fatal.assert_called_once()
        self.assertIn("Missing main_path: Is /dev/sdb1 mounted with the option subvolid=5?", mock_log_fatal.call_args[0][0])

    @patch('os.rename')
    @patch('btrfsutil.create_snapshot', side_effect=snapper_rollback.btrfsutil.BtrfsUtilError("Snapshot failed"))
    @patch('btrfsutil.set_default_subvolume')
    @patch.object(snapper_rollback.LOG, 'error')
    @patch.object(snapper_rollback.LOG, 'info') # For the "Moving back" message
    @patch('os.path.isdir', return_value=False) # Assume main_path doesn't exist after rename, before snapshot
    def test_rollback_create_snapshot_fails_and_revert(self, mock_isdir, mock_log_info, mock_log_error, mock_set_default, mock_create_snapshot, mock_rename):
        # First rename call (original)
        # Second rename call (revert)
        mock_rename_revert = MagicMock()
        def rename_side_effect(src, dst):
            if src == "main_path": # Initial rename
                return None
            elif src == "new_name_path": # Revert rename
                mock_rename_revert(src, dst)
                return None
            raise AssertionError(f"Unexpected rename call: {src} to {dst}")

        mock_rename.side_effect = rename_side_effect

        snapper_rollback.rollback("main_path", "new_name_path", "rollback_src_path", "/dev/sdb1")

        mock_rename.assert_any_call("main_path", "new_name_path")
        mock_create_snapshot.assert_called_once_with("rollback_src_path", "main_path")
        mock_log_error.assert_called_once_with("Snapshot failed")

        # Check if the revert was attempted
        mock_isdir.assert_called_once_with("main_path") # Check before trying to move back
        mock_log_info.assert_any_call("Moving new_name_path back to main_path")
        mock_rename_revert.assert_called_once_with("new_name_path", "main_path")
        mock_set_default.assert_not_called()


    @patch('os.rename')
    @patch('btrfsutil.create_snapshot')
    @patch('btrfsutil.set_default_subvolume', side_effect=snapper_rollback.btrfsutil.BtrfsUtilError("Set default failed"))
    @patch.object(snapper_rollback.LOG, 'error')
    @patch.object(snapper_rollback.LOG, 'info')
    @patch('os.path.isdir') # To control the revert logic path
    def test_rollback_set_default_fails_and_revert_logic(self, mock_isdir, mock_log_info, mock_log_error, mock_set_default, mock_create_snapshot, mock_rename):
        # If create_snapshot succeeds, main_path IS a directory.
        # So, the revert rename should NOT be called for the original volume.
        mock_isdir.return_value = True # main_path (the new snapshot) exists

        snapper_rollback.rollback("main_path", "new_name_path", "rollback_src_path", "/dev/sdb1")

        mock_rename.assert_called_once_with("main_path", "new_name_path") # Initial rename
        mock_create_snapshot.assert_called_once_with("rollback_src_path", "main_path")
        mock_set_default.assert_called_once_with("main_path")
        mock_log_error.assert_called_once_with("Set default failed")

        mock_isdir.assert_called_once_with("main_path")
        # Check that "Moving back..." was NOT called because os.path.isdir(subvol_main) is true
        for call_args in mock_log_info.call_args_list:
            self.assertNotIn("Moving new_name_path back to main_path", call_args[0][0])

        # Ensure the original rename was not reverted in this specific case
        # (i.e. mock_rename was only called once)
        self.assertEqual(mock_rename.call_count, 1)


    @patch('os.rename')
    @patch('btrfsutil.create_snapshot', side_effect=snapper_rollback.btrfsutil.BtrfsUtilError("Snapshot failed"))
    @patch.object(snapper_rollback.LOG, 'error')
    @patch.object(snapper_rollback.LOG, 'info')
    @patch.object(snapper_rollback.LOG, 'warning')
    @patch('os.path.isdir', return_value=False)
    def test_rollback_revert_rename_dry_run(self, mock_isdir, mock_log_warning, mock_log_info, mock_log_error, mock_create_snapshot, mock_rename_original):
        # Mock the initial rename to not error
        mock_rename_original.return_value = None

        # We are testing the dry_run effect on the *revert* rename
        snapper_rollback.rollback("main_path", "new_name_path", "rollback_src_path", "/dev/sdb1", dry_run=True)

        mock_rename_original.assert_not_called() # Initial rename not called in dry_run
        mock_create_snapshot.assert_not_called() # Snapshot not called in dry_run

        # The error handling for btrfsutil.BtrfsUtilError in rollback() is conditional on not dry_run.
        # So, if dry_run is True, the btrfsutil errors are not simulated/triggered,
        # and the revert logic inside the except block is not reached.
        # The dry_run flag is passed down to the `rollback` function, and its internal try-except
        # for btrfsutil errors will only attempt actual btrfs operations if not dry_run.
        # Therefore, a specific "dry_run revert log" is not expected from this path.
        # The main dry_run log should show the intended actions.
        log_calls = [c[0][0] for c in mock_log_info.call_args_list]
        self.assertIn("mv main_path new_name_path", log_calls)
        self.assertIn("btrfs subvolume snapshot rollback_src_path main_path", log_calls)
        # No error should be logged as operations are not performed.
        mock_log_error.assert_not_called()
        # No warning for revert mv, as it's not reached.
        mock_log_warning.assert_not_called()


    # --- Tests for snapper_rollback.main ---
    # These tests will integrate many of the above mocks.
    @patch('snapper_rollback.parse_args')
    @patch('snapper_rollback.read_config')
    @patch('builtins.input', return_value="CONFIRM")
    @patch('snapper_rollback.mount_subvol_id5')
    @patch('snapper_rollback.rollback')
    @patch('snapper_rollback.datetime') # Corrected patch target
    @patch.object(snapper_rollback.LOG, 'fatal') # To check for early exits
    @patch('sys.exit') # To prevent tests from exiting
    def test_main_successful_run(self, mock_sys_exit, mock_log_fatal, mock_snapper_datetime, mock_rollback, mock_mount_subvol, mock_input, mock_read_config, mock_parse_args):
        # Setup mock args
        mock_args = MagicMock()
        mock_args.snap_id = "123"
        mock_args.dry_run = False
        mock_args.config = "/fake/config.conf"
        mock_parse_args.return_value = mock_args

        # Setup mock config
        mock_config_obj = self.create_mock_config({
            "root": {
                "mountpoint": "/btrfs",
                "subvol_main": "@",
                "subvol_snapshots": "@snapshots",
                "dev": "/dev/sdb1"
            }
        })
        mock_read_config.return_value = mock_config_obj

        # Mock datetime
        mock_dt_obj = MagicMock()
        mock_dt_obj.strftime.return_value = "FAKE_DATE"
        mock_snapper_datetime.now.return_value = mock_dt_obj

        # Call main
        snapper_rollback.main()

        # Assertions
        mock_parse_args.assert_called_once()
        mock_read_config.assert_called_once_with("/fake/config.conf")
        mock_input.assert_called_once() # Check prompt if necessary
        self.assertIn("Are you SURE you want to rollback? Type 'CONFIRM' to continue:", mock_input.call_args[0][0])

        expected_mountpoint = snapper_rollback.pathlib.Path("/btrfs")
        expected_dev = "/dev/sdb1"
        mock_mount_subvol.assert_called_once_with(expected_mountpoint, source=expected_dev, dry_run=False)

        expected_subvol_main = expected_mountpoint / "@"
        expected_subvol_main_newname = snapper_rollback.pathlib.Path("/btrfs/@FAKE_DATE")
        expected_subvol_rollback_src = expected_mountpoint / "@snapshots" / "123" / "snapshot"

        mock_rollback.assert_called_once_with(
            expected_subvol_main,
            expected_subvol_main_newname,
            expected_subvol_rollback_src,
            expected_dev,
            dry_run=False
        )
        mock_log_fatal.assert_not_called()
        mock_sys_exit.assert_not_called()


    @patch('snapper_rollback.parse_args')
    @patch('snapper_rollback.read_config')
    @patch('builtins.input', return_value="NO") # User does not confirm
    @patch.object(snapper_rollback.LOG, 'fatal')
    @patch('sys.exit')
    def test_main_user_aborts_confirmation(self, mock_sys_exit, mock_log_fatal, mock_input, mock_read_config, mock_parse_args):
        mock_args = MagicMock()
        mock_args.config = "/fake/config.conf" # Needed for read_config call
        mock_parse_args.return_value = mock_args

        mock_config_obj = self.create_mock_config({"root": {"mountpoint": "mp", "subvol_main": "sm", "subvol_snapshots": "ss"}})
        mock_read_config.return_value = mock_config_obj

        snapper_rollback.main()

        mock_input.assert_called_once()
        mock_log_fatal.assert_called_once_with("Bad confirmation, exiting...")
        mock_sys_exit.assert_called_once_with(0)


    @patch('snapper_rollback.parse_args')
    @patch('snapper_rollback.read_config')
    @patch('builtins.input', side_effect=KeyboardInterrupt) # User hits Ctrl+C
    @patch('sys.exit')
    def test_main_user_interrupts_confirmation(self, mock_sys_exit, mock_input, mock_read_config, mock_parse_args):
        mock_args = MagicMock()
        mock_args.config = "/fake/config.conf"
        mock_parse_args.return_value = mock_args

        mock_config_obj = self.create_mock_config({"root": {"mountpoint": "mp", "subvol_main": "sm", "subvol_snapshots": "ss"}})
        mock_read_config.return_value = mock_config_obj

        snapper_rollback.main()
        mock_sys_exit.assert_called_once_with(1)


    @patch('snapper_rollback.parse_args')
    @patch('snapper_rollback.read_config')
    @patch('builtins.input', return_value="CONFIRM")
    @patch('snapper_rollback.mount_subvol_id5', side_effect=PermissionError("Mount denied"))
    @patch('snapper_rollback.rollback') # Should not be called
    @patch.object(snapper_rollback.LOG, 'fatal')
    @patch('sys.exit')
    def test_main_permission_error_during_mount(self, mock_sys_exit, mock_log_fatal, mock_rollback, mock_mount_subvol, mock_input, mock_read_config, mock_parse_args):
        mock_args = MagicMock(); mock_args.snap_id="1"; mock_args.dry_run=False; mock_args.config = "cfg"
        mock_parse_args.return_value = mock_args
        mock_config_obj = self.create_mock_config({"root": {"mountpoint": "/mp", "subvol_main": "sm", "subvol_snapshots": "ss", "dev": "d"}})
        mock_read_config.return_value = mock_config_obj

        with patch('datetime.datetime') as mock_datetime: # main calculates date for newname
            mock_dt_obj = MagicMock(); mock_dt_obj.strftime.return_value = "DATE"
            mock_datetime.now.return_value = mock_dt_obj
            snapper_rollback.main()

        mock_mount_subvol.assert_called_once()
        mock_rollback.assert_not_called()
        mock_log_fatal.assert_called_once_with("Permission denied: Mount denied")
        mock_sys_exit.assert_called_once_with(1)

    @patch('snapper_rollback.parse_args')
    @patch('snapper_rollback.read_config')
    def test_main_missing_config_key(self, mock_read_config, mock_parse_args):
        mock_args = MagicMock(); mock_args.snap_id="1"; mock_args.dry_run=False; mock_args.config = "cfg"
        mock_parse_args.return_value = mock_args

        # Config missing 'subvol_main'
        mock_config_obj = self.create_mock_config({"root": {"mountpoint": "/mp", "subvol_snapshots": "ss"}})
        mock_read_config.return_value = mock_config_obj

        with self.assertRaises(configparser.NoOptionError), \
             patch('builtins.input'), \
             patch('sys.exit'): # Ensure script would try to exit
            snapper_rollback.main()
            # The NoOptionError for subvol_main should propagate from config.get()

    @patch('snapper_rollback.parse_args')
    @patch('snapper_rollback.read_config')
    @patch('builtins.input', return_value="CONFIRM")
    @patch('snapper_rollback.mount_subvol_id5') # Assume mount succeeds
    @patch('snapper_rollback.rollback')
    @patch('snapper_rollback.datetime') # Corrected patch target
    def test_main_config_dev_optional_key_absent(self, mock_snapper_datetime, mock_rollback, mock_mount_subvol, mock_input, mock_read_config, mock_parse_args):
        # Setup mock args
        mock_args = MagicMock(); mock_args.snap_id = "123"; mock_args.dry_run = False; mock_args.config = "/fake/config.conf"
        mock_parse_args.return_value = mock_args

        # Setup mock config WITHOUT 'dev'
        mock_config_obj = self.create_mock_config({
            "root": {"mountpoint": "/btrfs", "subvol_main": "@", "subvol_snapshots": "@snapshots"}
        })
        mock_read_config.return_value = mock_config_obj

        mock_dt_obj = MagicMock(); mock_dt_obj.strftime.return_value = "FAKE_DATE"
        mock_snapper_datetime.now.return_value = mock_dt_obj

        snapper_rollback.main() # Should run without error due to missing 'dev'

        expected_mountpoint = snapper_rollback.pathlib.Path("/btrfs")
        # dev is None because it's missing and handled by try-except NoOptionError
        mock_mount_subvol.assert_called_once_with(expected_mountpoint, source=None, dry_run=False)

        expected_subvol_main = expected_mountpoint / "@"
        expected_subvol_main_newname = snapper_rollback.pathlib.Path("/btrfs/@FAKE_DATE")
        expected_subvol_rollback_src = expected_mountpoint / "@snapshots" / "123" / "snapshot"

        mock_rollback.assert_called_once_with(
            expected_subvol_main,
            expected_subvol_main_newname,
            expected_subvol_rollback_src,
            None, # dev is None
            dry_run=False
        )


if __name__ == '__main__':
    # This allows running the tests directly from the command line
    unittest.main()
