function elapsed_s = v6_matlab_batch(in_path, out_path)
%V6_MATLAB_BATCH MATLAB side of the V6 cross-check (SPEC §8 V6; decisions.md D23).
%   elapsed_s = v6_matlab_batch(in_path, out_path)
%
%   Inputs: in_path  Parquet file, one row per case with the dcct.solve_rack inputs (units as
%     there); out_path  Parquet file written with the dcct.solve_rack_batch output.
%   Output: elapsed_s  wall time of dcct.solve_rack_batch alone [s] (no file or start-up time).
%   Also solves the Day 8 dataset chunks (dcct.data.generate, decisions.md D25).
%   Base MATLAB only (parquetread/parquetwrite), so CI can run it.
    tbl = parquetread(in_path);
    cfg = dcct.load_config();
    t = tic;
    out = dcct.solve_rack_batch(tbl, cfg);
    elapsed_s = toc(t);
    parquetwrite(out_path, out);
end
