function process(command, logfile, timeoutSeconds)
% Execute an argument array directly; no shell quoting/interpolation.
args = java.util.ArrayList;
for k = 1:numel(command), args.add(java.lang.String(char(command{k}))); end
builder = java.lang.ProcessBuilder(args);
% The GUI's heap budget belongs to external ImageJ JVMs, not MATLAB's JVM.
% Python helpers inherit this environment and pass it to their Java children.
if strcmp(getenv('MORSTORM_CHILD_JAVA_MEMORY'), '1')
    childEnvironment = builder.environment();
    optionNames = {'JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS'};
    for k = 1:numel(optionNames)
        name = optionNames{k};
        value = getenv(['MORSTORM_CHILD_' name]);
        if isempty(value)
            childEnvironment.remove(java.lang.String(name));
        else
            childEnvironment.put(java.lang.String(name), java.lang.String(value));
        end
    end
end
builder.redirectErrorStream(true);
builder.redirectOutput(java.io.File(char(logfile)));
p = builder.start();
finished = p.waitFor(int64(timeoutSeconds), java.util.concurrent.TimeUnit.SECONDS);
if ~finished
    p.destroyForcibly(); error('morstorm:Timeout', 'External process timed out; see %s', logfile);
end
if p.exitValue() ~= 0
    error('morstorm:Process', 'External process exited %d; see %s', p.exitValue(), logfile);
end
end
