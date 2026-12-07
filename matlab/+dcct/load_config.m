function cfg = load_config(path)
%LOAD_CONFIG Read a config JSON file (SPEC §6: no magic numbers in code).
%   cfg = dcct.load_config()      reads config/reference_rack.json in the repo root.
%   cfg = dcct.load_config(path)  reads the given JSON file.
%
%   Returns a struct; units are encoded in the field-name suffixes.
%   Python twin: dcct.physics.config.load_config.
    if nargin < 1
        repo_root = fileparts(fileparts(fileparts(mfilename('fullpath'))));
        path = fullfile(repo_root, 'config', 'reference_rack.json');
    end
    cfg = jsondecode(fileread(path));
end
