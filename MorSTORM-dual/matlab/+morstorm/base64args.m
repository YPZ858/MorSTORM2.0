function encoded = base64args(args)
% Legacy Windows JVM launchers narrow command arguments to the ANSI codepage.
% Use ASCII transport and decode UTF-8 inside the bridge JVM.
encoded=repmat({''},size(args));
for k=1:numel(args)
    bytes=unicode2native(char(args{k}),'UTF-8');
    if ~isempty(bytes), encoded{k}=matlab.net.base64encode(bytes); end
end
end
