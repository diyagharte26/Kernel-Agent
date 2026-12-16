# RPM of KernelAgent for SUSE Linux Enterprise Server 15 SP5 and newer, SLES 16, SLES for SAP Applications and
# openSUSE. It packages the program folder from the Linux release archive with a systemd service: the program in
# /usr/lib/kernelagent, the command /usr/bin/kernelagent.
# Built by packaging/linux/build.sh (and the release workflow), or on the Open Build Service from the release
# archive: see docs/deploy-linux.md.
#
# The program is built with PyInstaller and brings its own Python and libraries: they are not stripped, have no
# debug information to extract, and are not offered to other packages (AutoReqProv: no).
%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none

%ifarch aarch64
%global ka_arch arm64
%else
%global ka_arch x86_64
%endif
# The release archive is kernelagent-<tag>-linux-<arch>; build.sh passes its exact name.
%{!?ka_dir: %global ka_dir kernelagent-v%{version}-linux-%{ka_arch}}

Name:           kernelagent
Version:        0.1.0
Release:        0
Summary:        AI SRE agent for Linux and SAP fleets, with approvals before every change
License:        Apache-2.0
URL:            https://github.com/diyagharte2610/KernelAgent
Source0:        %{ka_dir}.tar.gz
ExclusiveArch:  x86_64 aarch64
AutoReqProv:    no
BuildRequires:  systemd-rpm-macros
BuildRequires:  sysuser-tools
Requires:       openssh-clients
%sysusers_requires
%{?systemd_ordering}

%description
KernelAgent diagnoses Linux and SAP fleets in a chat. It reads live state from monitoring over MCP, runs read-only
diagnostics over SSH, searches the official SUSE documentation and writes root-cause reports. Changes are proposed
as a plan with backups and rollback, and nothing runs until you approve it. Role profiles give the agent a job,
such as RCA investigator or cluster doctor, with the tools that job may use.

This package runs KernelAgent as the kernelagent systemd service on one admin host; the managed hosts need nothing
installed. Settings are in /etc/kernelagent/kernelagent.env and data in /var/lib/kernelagent.

%prep
%setup -q -n %{ka_dir}

%build
%sysusers_generate_pre systemd/kernelagent-sysusers.conf kernelagent kernelagent.conf

%install
install -d %{buildroot}%{_prefix}/lib/kernelagent %{buildroot}%{_bindir}
cp -a kernelagent _internal %{buildroot}%{_prefix}/lib/kernelagent/
ln -s ../lib/kernelagent/kernelagent %{buildroot}%{_bindir}/kernelagent
install -D -m 0644 systemd/kernelagent.service %{buildroot}%{_unitdir}/kernelagent.service
install -D -m 0644 systemd/kernelagent.env %{buildroot}%{_sysconfdir}/kernelagent/kernelagent.env
install -D -m 0644 systemd/kernelagent-sysusers.conf %{buildroot}%{_sysusersdir}/kernelagent.conf
install -d -m 0700 %{buildroot}%{_sharedstatedir}/kernelagent
install -d %{buildroot}%{_sbindir}
ln -s service %{buildroot}%{_sbindir}/rckernelagent

%pre -f kernelagent.pre
%service_add_pre kernelagent.service

%post
%service_add_post kernelagent.service
if [ "$1" -eq 1 ]; then
  echo "KernelAgent is installed. Start it and get the link to the web UI with:"
  echo "  sudo systemctl enable --now kernelagent"
  echo "  sudo kernelagent open --no-browser"
fi

%preun
%service_del_preun kernelagent.service

%postun
%service_del_postun kernelagent.service

%files
%license LICENSE
%doc README.md
%{_bindir}/kernelagent
%{_prefix}/lib/kernelagent
%{_sbindir}/rckernelagent
%{_unitdir}/kernelagent.service
%{_sysusersdir}/kernelagent.conf
%dir %{_sysconfdir}/kernelagent
%config(noreplace) %{_sysconfdir}/kernelagent/kernelagent.env
%dir %attr(0700,kernelagent,kernelagent) %{_sharedstatedir}/kernelagent

%changelog
